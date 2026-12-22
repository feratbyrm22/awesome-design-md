#!/usr/bin/env python3
"""
Read-only AWS cost audit: finds idle / orphaned resources that keep billing.

SAFETY: every AWS API call goes through a guard with an exact allowlist of the
read operations this script needs (see ALLOWED_OPERATIONS). Anything else
(Delete, Stop, Modify, even an unlisted Get) raises before the request is sent.

Usage:
    python cost_audit.py                       # all enabled regions
    python cost_audit.py --regions us-east-1 eu-central-1
    python cost_audit.py --profile prod --json report.json --csv report.csv

Required IAM: the AWS managed policy "ReadOnlyAccess" is enough. README.md has
a minimal policy.

Exit codes: 0 = every check ran, 1 = could not start (credentials/profile),
2 = at least one check failed, so the report is incomplete.

Cost figures are ESTIMATES based on us-east-1 on-demand list prices
(see PRICES below). Check the real numbers in Cost Explorer before acting.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

# ---------------------------------------------------------------------------
# Read-only guard
# ---------------------------------------------------------------------------
ALLOWED_OPERATIONS = {
    "ec2": {"DescribeRegions", "DescribeVolumes", "DescribeSnapshots", "DescribeImages",
            "DescribeAddresses", "DescribeInstances", "DescribeNatGateways"},
    "cloudwatch": {"GetMetricStatistics"},
    "elbv2": {"DescribeLoadBalancers", "DescribeTargetGroups", "DescribeTargetHealth"},
    "elb": {"DescribeLoadBalancers"},
    "rds": {"DescribeDBInstances", "DescribeDBSnapshots"},
    "logs": {"DescribeLogGroups"},
}
# botocore calls these itself to sign in with role, SSO and `aws login` profiles.
# They only issue temporary credentials; they do not touch account resources.
CREDENTIAL_OPERATIONS = {
    "sts": {"AssumeRole", "AssumeRoleWithWebIdentity"},
    "sso": {"GetRoleCredentials"},
    "sso-oidc": {"CreateToken"},
    "signin": {"CreateOAuth2Token"},
}


class WriteAttemptBlocked(RuntimeError):
    pass


def _guard(model, **_):
    service = model.service_model.service_name
    if (model.name not in ALLOWED_OPERATIONS.get(service, ())
            and model.name not in CREDENTIAL_OPERATIONS.get(service, ())):
        raise WriteAttemptBlocked(f"Blocked AWS call outside the allowlist: {service}.{model.name}")


def make_session(profile: str | None) -> boto3.Session:
    session = boto3.Session(profile_name=profile) if profile else boto3.Session()
    # Registered on the session's event system, so it applies to every client.
    session.events.register("before-parameter-build.*.*", _guard)
    return session


# ---------------------------------------------------------------------------
# Price table (USD, us-east-1 on-demand, checked against the public AWS price
# list on 2026-12-22)
# ---------------------------------------------------------------------------
PRICES = {
    "ebs_gb_month": {"gp2": 0.10, "gp3": 0.08, "io1": 0.125, "io2": 0.125,
                     "st1": 0.045, "sc1": 0.015, "standard": 0.05},
    "gp3_iops_month": 0.005,      # above the 3000 included
    "gp3_mibps_month": 0.04,      # above the 125 MiB/s included
    "piops_month": 0.065,         # io1, and io2 up to 32000 IOPS
    "snapshot_gb_month": 0.05,
    "snapshot_archive_gb_month": 0.0125,
    "eip_hour": 0.005,            # every public IPv4 is billed since Feb 2024
    "nat_hour": 0.045,
    "alb_hour": 0.0225,
    "nlb_hour": 0.0225,
    "clb_hour": 0.025,
    "rds_storage_gb_month": {"gp2": 0.115, "gp3": 0.115, "io1": 0.125, "io2": 0.125,
                             "standard": 0.10},
    "rds_snapshot_gb_month": 0.095,
    "logs_gb_month": 0.03,
}
HOURS_PER_MONTH = 730

# Linux on-demand $/hour for common instance sizes; unknown types get None.
EC2_HOURLY = {
    "t3.nano": 0.0052, "t3.micro": 0.0104, "t3.small": 0.0208, "t3.medium": 0.0416,
    "t3.large": 0.0832, "t3.xlarge": 0.1664, "t3.2xlarge": 0.3328,
    "t2.micro": 0.0116, "t2.small": 0.023, "t2.medium": 0.0464, "t2.large": 0.0928,
    "m5.large": 0.096, "m5.xlarge": 0.192, "m5.2xlarge": 0.384, "m5.4xlarge": 0.768,
    "m6i.large": 0.096, "m6i.xlarge": 0.192, "m6i.2xlarge": 0.384,
    "c5.large": 0.085, "c5.xlarge": 0.17, "c5.2xlarge": 0.34,
    "r5.large": 0.126, "r5.xlarge": 0.252, "r5.2xlarge": 0.504,
    "g4dn.xlarge": 0.526, "g5.xlarge": 1.006, "p3.2xlarge": 3.06,
}
# Single-AZ $/hour as (MySQL and MariaDB, PostgreSQL). Other engines get None.
RDS_HOURLY = {
    "db.t3.micro": (0.017, 0.018), "db.t3.small": (0.034, 0.036),
    "db.t3.medium": (0.068, 0.072), "db.t3.large": (0.136, 0.145),
    "db.m5.large": (0.171, 0.178), "db.m5.xlarge": (0.342, 0.356),
    "db.r5.large": (0.24, 0.25), "db.r5.xlarge": (0.48, 0.50),
}
RDS_ENGINE_COLUMN = {"mysql": 0, "mariadb": 0, "postgres": 1}


@dataclass
class Finding:
    region: str
    service: str
    resource_id: str
    issue: str
    monthly_usd: float | None
    detail: str = ""
    tags: dict = field(default_factory=dict)
    upper_bound: bool = False     # True: the real cost is at most monthly_usd


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def now() -> datetime:
    return datetime.now(timezone.utc)


def tags_of(obj) -> dict:
    return {t["Key"]: t["Value"] for t in (obj.get("Tags") or obj.get("TagList") or [])}


def paginate(client, op, key, **kw):
    for page in client.get_paginator(op).paginate(**kw):
        yield from page.get(key, [])


def metric_sum(cw, namespace, metric, dims, days, stat="Sum"):
    """Sum (or max) of a metric over the last `days`. None if no datapoints."""
    resp = cw.get_metric_statistics(
        Namespace=namespace, MetricName=metric, Dimensions=dims,
        StartTime=now() - timedelta(days=days), EndTime=now(),
        Period=86400, Statistics=[stat],
    )
    pts = [p[stat] for p in resp.get("Datapoints", [])]
    if not pts:
        return None
    return max(pts) if stat == "Maximum" else sum(pts)


def metric_avg(cw, namespace, metric, dims, days):
    resp = cw.get_metric_statistics(
        Namespace=namespace, MetricName=metric, Dimensions=dims,
        StartTime=now() - timedelta(days=days), EndTime=now(),
        Period=86400, Statistics=["Average"],
    )
    pts = [p["Average"] for p in resp.get("Datapoints", [])]
    return sum(pts) / len(pts) if pts else None


def too_new(created, args) -> bool:
    """True if the resource is younger than the metric window, so "idle" proves nothing."""
    return created is not None and created > now() - timedelta(days=args.days)


def volume_cost(v) -> float | None:
    """Monthly cost of a volume including provisioned performance. None if unknown type."""
    kind, iops = v["VolumeType"], v.get("Iops") or 0
    price = PRICES["ebs_gb_month"].get(kind)
    if price is None:
        return None
    cost = v["Size"] * price
    if kind == "gp3":
        cost += max(iops - 3000, 0) * PRICES["gp3_iops_month"]
        cost += max((v.get("Throughput") or 0) - 125, 0) * PRICES["gp3_mibps_month"]
    elif kind == "io1":
        cost += iops * PRICES["piops_month"]
    elif kind == "io2":           # tiered: 100% / 70% / 49% of the base price
        cost += PRICES["piops_month"] * (min(iops, 32000)
                                         + 0.70 * min(max(iops - 32000, 0), 32000)
                                         + 0.49 * max(iops - 64000, 0))
    return cost


def gp3_saving(v) -> float:
    """Saving from moving a gp2 volume to gp3 with the same IOPS and throughput."""
    same = {"VolumeType": "gp3", "Size": v["Size"],
            "Iops": min(max(3 * v["Size"], 3000), 16000),
            "Throughput": 250 if v["Size"] >= 334 else 125}
    return volume_cost(v) - volume_cost(same)


def money(v):
    return None if v is None else round(v, 2)


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
def check_ebs(ec2, region, args):
    out = []
    # A stopped instance is reported with the full cost of its volumes, so a gp2
    # saving on the same volume would be counted twice.
    stopped = {i["InstanceId"]
               for res in paginate(ec2, "describe_instances", "Reservations",
                                   Filters=[{"Name": "instance-state-name", "Values": ["stopped"]}])
               for i in res["Instances"]}
    for v in paginate(ec2, "describe_volumes", "Volumes"):
        if v["State"] == "available":
            cost = volume_cost(v)
            out.append(Finding(region, "EBS", v["VolumeId"], "Unattached volume",
                               money(cost), f'{v["Size"]} GiB {v["VolumeType"]}, created {v["CreateTime"]:%Y-%m-%d}'
                               + ("" if cost is not None else " (price not in table)"), tags_of(v)))
        elif (v["VolumeType"] == "gp2"
              and not any(a.get("InstanceId") in stopped for a in v.get("Attachments", []))):
            out.append(Finding(region, "EBS", v["VolumeId"], "gp2 volume (gp3 is cheaper)",
                               money(gp3_saving(v)),
                               f'{v["Size"]} GiB, saving at equal performance', tags_of(v)))
    return out


def check_snapshots(ec2, region, args):
    out = []
    cutoff = now() - timedelta(days=args.snapshot_days)
    ami_snaps = set()
    for img in paginate(ec2, "describe_images", "Images", Owners=["self"],
                        IncludeDisabled=True):
        for bdm in img.get("BlockDeviceMappings", []):
            sid = bdm.get("Ebs", {}).get("SnapshotId")
            if sid:
                ami_snaps.add(sid)
    live_vols = {v["VolumeId"] for v in paginate(ec2, "describe_volumes", "Volumes")}
    for s in paginate(ec2, "describe_snapshots", "Snapshots", OwnerIds=["self"]):
        if s["StartTime"] > cutoff or s["SnapshotId"] in ami_snaps:
            continue
        # Snapshots are incremental, so the full size is only an upper bound.
        full = s.get("FullSnapshotSizeInBytes")
        gb = full / 1024 ** 3 if full else s["VolumeSize"]
        archived = s.get("StorageTier") == "archive"
        price = PRICES["snapshot_archive_gb_month" if archived else "snapshot_gb_month"]
        orphan = s.get("VolumeId") not in live_vols
        out.append(Finding(region, "EBS Snapshot", s["SnapshotId"],
                           f'Older than {args.snapshot_days} days' + (", source volume deleted" if orphan else ""),
                           money(gb * price),
                           f'{gb:.0f} GiB full size{", archived" if archived else ""}, '
                           f'{s["StartTime"]:%Y-%m-%d}', tags_of(s), upper_bound=True))
    return out


def check_eips(ec2, region, args):
    out = []
    for a in ec2.describe_addresses().get("Addresses", []):
        if a.get("PublicIpv4Pool", "").startswith("ipv4pool-"):
            continue  # brought by the customer (BYOIP), AWS does not bill it
        if not (a.get("AssociationId") or a.get("InstanceId")):
            out.append(Finding(region, "Elastic IP", a.get("AllocationId", a.get("PublicIp")),
                               "Unassociated Elastic IP",
                               money(PRICES["eip_hour"] * HOURS_PER_MONTH), a.get("PublicIp", ""),
                               tags_of(a)))
    return out


def check_ec2(ec2, cw, region, args):
    out = []
    vols = {v["VolumeId"]: v for v in paginate(ec2, "describe_volumes", "Volumes")}
    for res in paginate(ec2, "describe_instances", "Reservations"):
        for i in res["Instances"]:
            iid, itype, state = i["InstanceId"], i["InstanceType"], i["State"]["Name"]
            if state == "stopped":
                attached = [vols[b["Ebs"]["VolumeId"]] for b in i.get("BlockDeviceMappings", [])
                            if b.get("Ebs", {}).get("VolumeId") in vols]
                gb = sum(v["Size"] for v in attached)
                costs = [volume_cost(v) for v in attached]
                out.append(Finding(region, "EC2", iid, "Stopped instance (EBS still billed)",
                                   money(None if None in costs else sum(costs)), f"{itype}, {gb} GiB attached, "
                                   f"reason: {i.get('StateTransitionReason', '')}", tags_of(i)))
            elif state == "running" and not too_new(i.get("LaunchTime"), args):
                dims = [{"Name": "InstanceId", "Value": iid}]
                avg = metric_avg(cw, "AWS/EC2", "CPUUtilization", dims, args.days)
                peak = metric_sum(cw, "AWS/EC2", "CPUUtilization", dims, args.days, "Maximum")
                if avg is not None and avg < args.cpu_threshold and (peak or 0) < 20:
                    # The table holds Linux on-demand prices only.
                    listed = (i.get("PlatformDetails", "Linux/UNIX") == "Linux/UNIX"
                              and not i.get("Platform") and not i.get("InstanceLifecycle"))
                    hourly = EC2_HOURLY.get(itype) if listed else None
                    out.append(Finding(region, "EC2", iid,
                                       f"Idle: avg CPU {avg:.1f}% / peak {peak or 0:.1f}% over {args.days}d",
                                       money(hourly * HOURS_PER_MONTH) if hourly else None,
                                       itype + ("" if hourly else " (price not in table)"), tags_of(i)))
    return out


def check_nat(ec2, cw, region, args):
    out = []
    for n in paginate(ec2, "describe_nat_gateways", "NatGateways",
                      Filter=[{"Name": "state", "Values": ["available"]}]):
        dims = [{"Name": "NatGatewayId", "Value": n["NatGatewayId"]}]
        if too_new(n.get("CreateTime"), args):
            continue
        # Uploads and downloads are separate metrics; a gateway may only do one.
        b = sum(metric_sum(cw, "AWS/NATGateway", m, dims, args.days) or 0
                for m in ("BytesOutToDestination", "BytesOutToSource"))
        if b < 1024 ** 3:  # < 1 GiB in the window
            addrs = n.get("NatGatewayAddresses", [])
            ips = sum(1 for a in addrs if a.get("PublicIp"))
            # A regional gateway is billed per availability zone.
            zones = (len({a.get("AvailabilityZone") for a in addrs}) or 1
                     if n.get("AvailabilityMode") == "regional" else 1)
            hourly = zones * PRICES["nat_hour"] + ips * PRICES["eip_hour"]
            out.append(Finding(region, "NAT Gateway", n["NatGatewayId"],
                               f"Near-zero traffic ({b / 1024 ** 2:.1f} MiB in {args.days}d)",
                               money(hourly * HOURS_PER_MONTH),
                               f"{n.get('VpcId', '')}, incl. {ips} public IP", tags_of(n)))
    return out


def check_elbv2(elb, cw, region, args):
    out = []
    for lb in paginate(elb, "describe_load_balancers", "LoadBalancers"):
        arn, kind = lb["LoadBalancerArn"], lb["Type"]
        if kind not in ("application", "network"):
            continue
        if too_new(lb.get("CreatedTime"), args):
            continue
        tgs = list(paginate(elb, "describe_target_groups", "TargetGroups", LoadBalancerArn=arn))
        targets = sum(len(elb.describe_target_health(TargetGroupArn=tg["TargetGroupArn"])
                          ["TargetHealthDescriptions"]) for tg in tgs)
        dim_val = arn.split(":loadbalancer/")[-1]
        # NewFlowCount would miss long-lived NLB connections, so use bytes there.
        ns, metric = (("AWS/ApplicationELB", "RequestCount") if kind == "application"
                      else ("AWS/NetworkELB", "ProcessedBytes"))
        traffic = metric_sum(cw, ns, metric, [{"Name": "LoadBalancer", "Value": dim_val}], args.days) or 0
        # With traffic: unhealthy targets are an outage, not waste, and no target
        # groups at all usually means a redirect-only load balancer.
        empty = bool(tgs) and targets == 0
        if traffic == 0 or empty:
            why = "no registered targets" if empty else f"no traffic in {args.days}d"
            hourly = PRICES["alb_hour"] if kind == "application" else PRICES["nlb_hour"]
            out.append(Finding(region, f"{kind.upper()[:1]}LB", lb["LoadBalancerName"],
                               f"Unused load balancer ({why})", money(hourly * HOURS_PER_MONTH),
                               f"{len(tgs)} target groups", {}))
    return out


def check_clb(elb, cw, region, args):
    out = []
    for lb in paginate(elb, "describe_load_balancers", "LoadBalancerDescriptions"):
        if too_new(lb.get("CreatedTime"), args):
            continue
        # RequestCount covers HTTP requests and, on TCP listeners, connections.
        traffic = metric_sum(cw, "AWS/ELB", "RequestCount",
                             [{"Name": "LoadBalancerName", "Value": lb["LoadBalancerName"]}], args.days) or 0
        if not lb.get("Instances") or traffic == 0:
            why = "no instances" if not lb.get("Instances") else f"no traffic in {args.days}d"
            out.append(Finding(region, "CLB", lb["LoadBalancerName"], f"Unused classic LB ({why})",
                               money(PRICES["clb_hour"] * HOURS_PER_MONTH), "", {}))
    return out


def check_rds(rds, cw, region, args):
    out = []
    for db in paginate(rds, "describe_db_instances", "DBInstances"):
        dbid, cls = db["DBInstanceIdentifier"], db["DBInstanceClass"]
        engine = db.get("Engine", "")
        multi = 2 if db.get("MultiAZ") else 1  # doubles both compute and storage
        # Aurora storage belongs to the cluster, and DocumentDB/Neptune also show up
        # here with other prices: report those without a figure instead of guessing.
        gb_price = (None if db.get("DBClusterIdentifier")
                    else PRICES["rds_storage_gb_month"].get(db.get("StorageType")))
        storage = None if gb_price is None else db.get("AllocatedStorage", 0) * gb_price * multi
        column = RDS_ENGINE_COLUMN.get(engine)
        hourly = RDS_HOURLY[cls][column] if cls in RDS_HOURLY and column is not None else None
        compute = hourly * HOURS_PER_MONTH * multi if hourly else None
        if db["DBInstanceStatus"] == "stopped":
            out.append(Finding(region, "RDS", dbid,
                               "Stopped DB (storage still billed; AWS auto-starts it after 7 days)",
                               money(storage), f"{cls} {engine}", tags_of(db)))
            continue
        if too_new(db.get("InstanceCreateTime"), args):
            continue
        conns = metric_sum(cw, "AWS/RDS", "DatabaseConnections",
                           [{"Name": "DBInstanceIdentifier", "Value": dbid}], args.days, "Maximum")
        if conns is not None and conns == 0:
            known = compute is not None and storage is not None
            out.append(Finding(region, "RDS", dbid, f"0 connections in {args.days}d",
                               money(compute + storage) if known else None,
                               f"{cls} {engine}{' Multi-AZ' if multi == 2 else ''}, "
                               f"{db.get('AllocatedStorage')} GiB{'' if known else ' (price not in table)'}",
                               tags_of(db)))
    cutoff = now() - timedelta(days=args.snapshot_days)
    for s in paginate(rds, "describe_db_snapshots", "DBSnapshots", SnapshotType="manual"):
        t = s.get("SnapshotCreateTime")
        if t and t < cutoff:
            out.append(Finding(region, "RDS Snapshot", s["DBSnapshotIdentifier"],
                               f"Manual snapshot older than {args.snapshot_days} days",
                               money(s.get("AllocatedStorage", 0) * PRICES["rds_snapshot_gb_month"]),
                               f'{s.get("AllocatedStorage")} GiB, {t:%Y-%m-%d}', tags_of(s),
                               upper_bound=True))
    return out


def check_logs(logs, region, args):
    out = []
    for g in paginate(logs, "describe_log_groups", "logGroups"):
        gb = g.get("storedBytes", 0) / 1024 ** 3
        if "retentionInDays" not in g and gb >= args.min_log_gb:
            out.append(Finding(region, "CloudWatch Logs", g["logGroupName"],
                               "No retention policy (kept forever)",
                               money(gb * PRICES["logs_gb_month"]), f"{gb:.2f} GB stored", {},
                               upper_bound=True))
    return out


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------
def audit_region(session, region, args, errors):
    cfg = Config(region_name=region, retries={"max_attempts": 8, "mode": "adaptive"})
    ec2 = session.client("ec2", config=cfg)
    cw = session.client("cloudwatch", config=cfg)
    checks = [
        ("ebs", lambda: check_ebs(ec2, region, args)),
        ("snapshots", lambda: check_snapshots(ec2, region, args)),
        ("eip", lambda: check_eips(ec2, region, args)),
        ("ec2", lambda: check_ec2(ec2, cw, region, args)),
        ("nat", lambda: check_nat(ec2, cw, region, args)),
        ("elbv2", lambda: check_elbv2(session.client("elbv2", config=cfg), cw, region, args)),
        ("clb", lambda: check_clb(session.client("elb", config=cfg), cw, region, args)),
        ("rds", lambda: check_rds(session.client("rds", config=cfg), cw, region, args)),
        ("logs", lambda: check_logs(session.client("logs", config=cfg), region, args)),
    ]
    findings = []
    for name, fn in checks:
        try:
            findings.extend(fn())
        except WriteAttemptBlocked:
            raise
        except (ClientError, BotoCoreError) as e:
            errors.append(f"{region}/{name}: {e}")
    return findings


def list_regions(session):
    ec2 = session.client("ec2", region_name="us-east-1")
    return sorted(r["RegionName"] for r in ec2.describe_regions(AllRegions=False)["Regions"])


def print_table(findings, errors=()):
    if not findings:
        print("No idle resources found" + (" in the checks that completed." if errors else "."))
        return
    findings = sorted(findings, key=lambda f: -(f.monthly_usd or 0))
    rows = [("REGION", "SERVICE", "RESOURCE", "ISSUE", "$/MONTH", "DETAIL")]
    for f in findings:
        rows.append((f.region, f.service, f.resource_id, f.issue,
                     "?" if f.monthly_usd is None else ("<=" if f.upper_bound else "") + f"{f.monthly_usd:,.2f}", f.detail))
    widths = [min(max(len(str(r[i])) for r in rows), 60) for i in range(len(rows[0]))]
    for r in rows:
        print("  ".join(str(c)[:60].ljust(w) for c, w in zip(r, widths)))


def summary(findings):
    by_service: dict[str, float] = {}
    for f in findings:
        by_service[f.service] = by_service.get(f.service, 0) + (f.monthly_usd or 0)
    total = sum(by_service.values())
    unknown = sum(1 for f in findings if f.monthly_usd is None)
    print("\nEstimated monthly waste by service:")
    for svc, v in sorted(by_service.items(), key=lambda kv: -kv[1]):
        print(f"  {svc:<18} ${v:>10,.2f}")
    print(f"  {'TOTAL':<18} ${total:>10,.2f}  (~${total * 12:,.0f}/year)")
    bounded = sum(f.monthly_usd or 0 for f in findings if f.upper_bound)
    if bounded:
        print(f"  ${bounded:,.2f} of the total is an upper bound (snapshots, logs); the real cost is lower")
    if unknown:
        print(f"  + {unknown} finding(s) without a price estimate")
    return total


def int_between(low, high):
    def parse(text):
        value = int(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return value
    return parse


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Read-only AWS idle-resource cost audit")
    p.add_argument("--profile")
    p.add_argument("--regions", nargs="*", help="default: all enabled regions")
    p.add_argument("--days", type=int_between(1, 455), default=14, help="metric look-back window (default 14)")
    p.add_argument("--cpu-threshold", type=float, default=5.0, help="avg CPU %% below = idle")
    p.add_argument("--snapshot-days", type=int_between(0, 36500), default=90)
    p.add_argument("--min-log-gb", type=float, default=1.0)
    p.add_argument("--json")
    p.add_argument("--csv")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        session = make_session(args.profile)
        regions = args.regions or list_regions(session)
    except (ClientError, BotoCoreError) as e:
        print(f"Could not start the audit, nothing was checked: {e}", file=sys.stderr)
        return 1
    findings, errors = [], []
    for r in regions:
        print(f"Scanning {r} ...", file=sys.stderr)
        findings.extend(audit_region(session, r, args, errors))

    print_table(findings, errors)
    total = summary(findings)

    if errors:
        print(f"\n{len(errors)} check(s) failed, this report is INCOMPLETE "
              "(usually missing permissions):", file=sys.stderr)
        for e in errors:
            print("  - " + e, file=sys.stderr)
    if args.json:
        with open(args.json, "w") as fh:
            json.dump({"generated_at": now().isoformat(), "estimated_monthly_usd": round(total, 2),
                       "findings": [asdict(f) for f in findings], "errors": errors},
                      fh, indent=2, default=str)
    if args.csv:
        with open(args.csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(asdict(findings[0]).keys()) if findings
                               else [f for f in Finding.__dataclass_fields__])
            w.writeheader()
            for f in findings:
                row = asdict(f)
                row["tags"] = json.dumps(row["tags"])
                w.writerow(row)
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
