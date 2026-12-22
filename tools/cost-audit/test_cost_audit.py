"""Offline tests using moto (a fake AWS). Run: pytest tools/cost-audit"""
import json
from datetime import timedelta

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

import cost_audit as ca

REGION = "us-east-1"


@pytest.fixture(autouse=True)
def fake_creds(monkeypatch):
    for k, v in {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
                 "AWS_DEFAULT_REGION": REGION}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("AWS_PROFILE", raising=False)


@mock_aws
def test_finds_waste_and_ignores_used_resources(tmp_path):
    ec2 = boto3.client("ec2", region_name=REGION)
    # waste: unattached 100 GiB gp3 volume, unassociated EIP
    ec2.create_volume(AvailabilityZone="us-east-1a", Size=100, VolumeType="gp3")
    ec2.allocate_address(Domain="vpc")
    # waste: stopped instance
    ami = ec2.describe_images(Owners=["amazon"])["Images"][0]["ImageId"]
    iid = ec2.run_instances(ImageId=ami, MinCount=1, MaxCount=1,
                            InstanceType="t3.micro")["Instances"][0]["InstanceId"]
    ec2.stop_instances(InstanceIds=[iid])
    # not waste: EIP attached to a running instance
    iid2 = ec2.run_instances(ImageId=ami, MinCount=1, MaxCount=1,
                             InstanceType="t3.micro")["Instances"][0]["InstanceId"]
    alloc = ec2.allocate_address(Domain="vpc")["AllocationId"]
    ec2.associate_address(AllocationId=alloc, InstanceId=iid2)
    # waste: log group with no retention (min-log-gb 0 so empty group counts)
    boto3.client("logs", region_name=REGION).create_log_group(logGroupName="/app/forever")

    report, table = tmp_path / "r.json", tmp_path / "r.csv"
    assert ca.main(["--regions", REGION, "--min-log-gb", "0",
                    "--json", str(report), "--csv", str(table)]) == 0
    findings = [ca.Finding(**f) for f in json.loads(report.read_text())["findings"]]
    assert len(table.read_text().splitlines()) == len(findings) + 1
    issues = {(f.service, f.issue.split(" (")[0]) for f in findings}

    assert ("EBS", "Unattached volume") in issues
    assert ("Elastic IP", "Unassociated Elastic IP") in issues
    assert ("EC2", "Stopped instance") in issues
    assert ("CloudWatch Logs", "No retention policy") in issues
    eips = [f for f in findings if f.service == "Elastic IP"]
    assert len(eips) == 1 and eips[0].resource_id != alloc
    vol = next(f for f in findings if f.issue == "Unattached volume")
    assert vol.monthly_usd == 8.0  # 100 GiB * $0.08


@mock_aws
def test_guard_blocks_writes():
    session = ca.make_session(None)
    ec2 = session.client("ec2", region_name=REGION)
    ec2.describe_volumes()  # read is fine
    with pytest.raises(ca.WriteAttemptBlocked):
        ec2.create_volume(AvailabilityZone="us-east-1a", Size=1)
    with pytest.raises(ca.WriteAttemptBlocked):
        session.client("s3", region_name=REGION).delete_bucket(Bucket="x")


@mock_aws
def test_guard_blocks_reads_outside_the_allowlist():
    with pytest.raises(ca.WriteAttemptBlocked):
        ca.make_session(None).client("secretsmanager", region_name=REGION).get_secret_value(SecretId="x")


def test_allowlist_holds_only_existing_read_operations():
    for service, operations in ca.ALLOWED_OPERATIONS.items():
        known = boto3.client(service, region_name=REGION).meta.service_model.operation_names
        assert operations <= set(known)
        assert all(op.startswith(("Describe", "Get")) for op in operations)
    for service, operations in ca.CREDENTIAL_OPERATIONS.items():
        known = boto3.client(service, region_name=REGION).meta.service_model.operation_names
        assert operations <= set(known)


@mock_aws
def test_role_profile_can_sign_in(tmp_path, monkeypatch):
    config = tmp_path / "config"
    config.write_text("[profile base]\naws_access_key_id=x\naws_secret_access_key=y\n"
                      "[profile prod]\nrole_arn=arn:aws:iam::123456789012:role/audit\n"
                      "source_profile=base\n")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(config))
    ec2 = ca.make_session("prod").client("ec2", region_name=REGION)
    assert ec2.describe_volumes()["Volumes"] == []
    with pytest.raises(ca.WriteAttemptBlocked):
        ec2.create_volume(AvailabilityZone="us-east-1a", Size=1)


# --- Checks against canned responses, for cases moto cannot produce ---------
OLD = ca.now() - timedelta(days=400)
NEW = ca.now() - timedelta(hours=1)
ARGS = ca.parse_args([])


class Fake:
    """Answers each operation with a canned response."""

    def __init__(self, **responses):
        self.responses = responses

    def __getattr__(self, op):
        return lambda **kw: self.responses.get(op, {})

    def get_paginator(self, op):
        fake = self

        class Paginator:
            def paginate(self, **kw):
                return [fake.responses.get(op, {})]
        return Paginator()


class Metrics:
    """CloudWatch with one datapoint per given metric."""

    def __init__(self, **values):
        self.values = values

    def get_metric_statistics(self, MetricName, Statistics, **kw):
        if MetricName not in self.values:
            return {"Datapoints": []}
        return {"Datapoints": [{Statistics[0]: self.values[MetricName]}]}


def volume(**kw):
    return {"VolumeId": "vol-1", "VolumeType": "gp3", "Size": 100, "State": "available",
            "CreateTime": OLD, **kw}


@pytest.mark.parametrize("kw, expected", [
    ({"Iops": 3000, "Throughput": 125}, 8.0),
    ({"Iops": 4000, "Throughput": 225}, 8 + 5 + 4),
    ({"VolumeType": "io1", "Iops": 1000}, 12.5 + 65),
    ({"VolumeType": "io2", "Iops": 70000}, 12.5 + 0.065 * (32000 + 0.7 * 32000 + 0.49 * 6000)),
    ({"VolumeType": "gp2", "Iops": 300}, 10.0),
    ({"VolumeType": "future"}, None),
])
def test_volume_cost(kw, expected):
    assert ca.volume_cost(volume(**kw)) == (None if expected is None else pytest.approx(expected))


@pytest.mark.parametrize("size, saving", [(100, 2.0), (2000, 40 - 15 - 5)])
def test_gp3_saving_keeps_performance(size, saving):
    assert ca.gp3_saving(volume(VolumeType="gp2", Size=size)) == pytest.approx(saving)


def test_stopped_instance_volumes_are_priced_once_and_by_type():
    vol = volume(VolumeType="gp2", State="in-use", Attachments=[{"InstanceId": "i-1"}])
    sc1 = volume(VolumeId="vol-2", VolumeType="sc1", State="in-use", Attachments=[{"InstanceId": "i-1"}])
    ec2 = Fake(describe_volumes={"Volumes": [vol, sc1]}, describe_instances={"Reservations": [{"Instances": [
        {"InstanceId": "i-1", "InstanceType": "t3.micro", "State": {"Name": "stopped"},
         "BlockDeviceMappings": [{"Ebs": {"VolumeId": "vol-1"}}, {"Ebs": {"VolumeId": "vol-2"}}]}]}]})
    assert ca.check_ebs(ec2, REGION, ARGS) == []
    [f] = ca.check_ec2(ec2, Metrics(), REGION, ARGS)
    assert f.monthly_usd == 11.5


def test_snapshots():
    def snap(sid, **kw):
        return {"SnapshotId": sid, "VolumeSize": 100, "StartTime": OLD, "VolumeId": "gone", **kw}
    ec2 = Fake(
        describe_images={"Images": [{"BlockDeviceMappings": [{"Ebs": {"SnapshotId": "ami"}}]}]},
        describe_snapshots={"Snapshots": [
            snap("ami"), snap("new", StartTime=NEW), snap("plain"),
            snap("sized", FullSnapshotSizeInBytes=10 * 1024 ** 3), snap("cold", StorageTier="archive")]})
    found = {f.resource_id: f for f in ca.check_snapshots(ec2, REGION, ARGS)}
    assert {k: f.monthly_usd for k, f in found.items()} == {"plain": 5.0, "sized": 0.5, "cold": 1.25}
    assert all(f.upper_bound for f in found.values())


def test_eip_ignores_customer_owned_addresses():
    ec2 = Fake(describe_addresses={"Addresses": [
        {"AllocationId": "a", "PublicIpv4Pool": "amazon"},
        {"AllocationId": "b", "PublicIpv4Pool": "ipv4pool-ec2-012345"},
        {"PublicIp": "1.2.3.4", "InstanceId": "i-1"}]})
    assert [f.resource_id for f in ca.check_eips(ec2, REGION, ARGS)] == ["a"]


@pytest.mark.parametrize("kw, cpu, expected", [
    ({}, 1, [("i-1", 7.59)]),
    ({}, 50, []),
    ({"LaunchTime": NEW}, 1, []),
    ({"PlatformDetails": "Windows"}, 1, [("i-1", None)]),
    ({"InstanceLifecycle": "spot"}, 1, [("i-1", None)]),
])
def test_running_instances(kw, cpu, expected):
    ec2 = Fake(describe_instances={"Reservations": [{"Instances": [
        {"InstanceId": "i-1", "InstanceType": "t3.micro", "State": {"Name": "running"},
         "LaunchTime": OLD, **kw}]}]})
    found = ca.check_ec2(ec2, Metrics(CPUUtilization=cpu), REGION, ARGS)
    assert [(f.resource_id, f.monthly_usd) for f in found] == expected


@pytest.mark.parametrize("kw, metrics, expected", [
    ({}, {}, [36.5]),
    ({"CreateTime": NEW}, {}, []),
    ({}, {"BytesOutToSource": 5 * 1024 ** 3}, []),       # download-only gateway is in use
    ({}, {"BytesOutToDestination": 5 * 1024 ** 3}, []),
    ({"AvailabilityMode": "regional", "NatGatewayAddresses": [
        {"PublicIp": "1.1.1.1", "AvailabilityZone": "a"},
        {"PublicIp": "2.2.2.2", "AvailabilityZone": "b"}]}, {}, [73.0]),
])
def test_nat(kw, metrics, expected):
    ec2 = Fake(describe_nat_gateways={"NatGateways": [
        {"NatGatewayId": "nat-1", "CreateTime": OLD,
         "NatGatewayAddresses": [{"PublicIp": "1.1.1.1"}], **kw}]})
    assert [f.monthly_usd for f in ca.check_nat(ec2, Metrics(**metrics), REGION, ARGS)] == expected


@pytest.mark.parametrize("kind, groups, targets, metrics, created, flagged", [
    ("application", 1, ["healthy"], {}, OLD, True),
    ("application", 1, ["healthy"], {"RequestCount": 9}, OLD, False),
    ("application", 1, [], {"RequestCount": 9}, OLD, True),             # only scanners hit it
    ("application", 1, ["unhealthy"], {"RequestCount": 9}, OLD, False),  # outage, not waste
    ("application", 0, [], {"RequestCount": 9}, OLD, False),            # redirect only
    ("application", 0, [], {}, NEW, False),
    ("network", 1, ["healthy"], {"ProcessedBytes": 9}, OLD, False),     # long-lived connections
])
def test_elbv2(kind, groups, targets, metrics, created, flagged):
    elb = Fake(
        describe_load_balancers={"LoadBalancers": [
            {"LoadBalancerArn": "arn:x:loadbalancer/app/n/1", "LoadBalancerName": "n",
             "Type": kind, "CreatedTime": created}]},
        describe_target_groups={"TargetGroups": [{"TargetGroupArn": "tg"}] * groups},
        describe_target_health={"TargetHealthDescriptions": [{"TargetHealth": {"State": t}} for t in targets]})
    assert bool(ca.check_elbv2(elb, Metrics(**metrics), REGION, ARGS)) is flagged


@pytest.mark.parametrize("instances, metrics, flagged", [
    ([], {"RequestCount": 9}, True), (["i"], {}, True), (["i"], {"RequestCount": 9}, False)])
def test_clb(instances, metrics, flagged):
    elb = Fake(describe_load_balancers={"LoadBalancerDescriptions": [
        {"LoadBalancerName": "n", "Instances": instances, "CreatedTime": OLD}]})
    assert bool(ca.check_clb(elb, Metrics(**metrics), REGION, ARGS)) is flagged


@pytest.mark.parametrize("kw, conns, expected", [
    ({}, 0, [23.91]),                                    # 0.017 * 730 + 100 * 0.115
    ({"MultiAZ": True}, 0, [47.82]),                     # storage is doubled too
    ({"Engine": "postgres"}, 0, [24.64]),
    ({"Engine": "sqlserver-ex"}, 0, [None]),
    ({"Engine": "aurora-mysql", "DBClusterIdentifier": "c", "StorageType": "aurora"}, 0, [None]),
    ({"DBInstanceStatus": "stopped", "MultiAZ": True}, 0, [23.0]),
    ({"InstanceCreateTime": NEW}, 0, []),
    ({}, 3, []),
])
def test_rds(kw, conns, expected):
    rds = Fake(describe_db_instances={"DBInstances": [
        {"DBInstanceIdentifier": "db", "DBInstanceClass": "db.t3.micro", "Engine": "mysql",
         "StorageType": "gp3", "AllocatedStorage": 100, "DBInstanceStatus": "available",
         "InstanceCreateTime": OLD, **kw}]})
    found = ca.check_rds(rds, Metrics(DatabaseConnections=conns), REGION, ARGS)
    assert [f.monthly_usd for f in found] == expected


# --- Failures must never look like a clean result ---------------------------
def denied(*_a, **_k):
    raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "DescribeVolumes")


@mock_aws
def test_failed_check_is_reported_and_changes_exit_code(monkeypatch, capsys):
    monkeypatch.setattr(ca, "check_ebs", denied)
    assert ca.main(["--regions", REGION]) == 2
    out = capsys.readouterr()
    assert "in the checks that completed" in out.out
    assert "INCOMPLETE" in out.err and f"{REGION}/ebs" in out.err


def test_unusable_credentials_exit_without_a_report(monkeypatch, capsys):
    monkeypatch.setattr(ca, "list_regions", denied)
    assert ca.main([]) == 1
    assert ca.main(["--profile", "does-not-exist"]) == 1
    out = capsys.readouterr()
    assert out.out == "" and "nothing was checked" in out.err


def test_rejects_invalid_window():
    with pytest.raises(SystemExit):
        ca.parse_args(["--days", "0"])
