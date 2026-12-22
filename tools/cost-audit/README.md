# AWS Cost Audit (salt-okunur / read-only)

Boşta duran ve hâlâ fatura üreten AWS kaynaklarını bulur. **Hiçbir şeyi silmez, durdurmaz, değiştirmez.**
Her API çağrısı bir korumadan geçer: yalnızca aracın kullandığı okuma çağrılarına tek tek izin verilir
(`ALLOWED_OPERATIONS` listesi), diğer her çağrı istek gönderilmeden `WriteAttemptBlocked` hatasıyla engellenir.
Tek istisna, rol ve SSO profilleriyle oturum açarken geçici anahtar alan çağrılardır; bunlar kaynaklara dokunmaz.

> Araç şu ana kadar yalnızca sahte AWS (moto) ve hazır yanıtlarla denendi, **gerçek bir AWS hesabında çalıştırılmadı.**

## Kurulum ve çalıştırma

```bash
pip install boto3
python tools/cost-audit/cost_audit.py                          # tüm aktif bölgeler
python tools/cost-audit/cost_audit.py --regions eu-central-1 us-east-1
python tools/cost-audit/cost_audit.py --profile prod --json rapor.json --csv rapor.csv
```

Gereken IAM izni: AWS managed `ReadOnlyAccess` veya yalnızca şu izinler:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Resource": "*",
    "Action": [
      "ec2:DescribeRegions", "ec2:DescribeVolumes", "ec2:DescribeSnapshots", "ec2:DescribeImages",
      "ec2:DescribeAddresses", "ec2:DescribeInstances", "ec2:DescribeNatGateways",
      "cloudwatch:GetMetricStatistics",
      "elasticloadbalancing:DescribeLoadBalancers", "elasticloadbalancing:DescribeTargetGroups",
      "elasticloadbalancing:DescribeTargetHealth",
      "rds:DescribeDBInstances", "rds:DescribeDBSnapshots",
      "logs:DescribeLogGroups"
    ]
  }]
}
```

Çıkış kodu: `0` tüm kontroller çalıştı, `1` araç başlayamadı (anahtar veya profil sorunu),
`2` en az bir kontrol başarısız oldu, yani rapor eksik.

## Neleri yakalar

| Servis | Kontrol |
|---|---|
| EBS | Hiçbir sunucuya bağlı olmayan disk; aynı performansta gp2 → gp3 tasarrufu |
| EBS Snapshot | 90 günden eski, AMI'ye bağlı olmayan snapshot (kaynak disk silinmişse belirtilir) |
| Elastic IP | Hiçbir kaynağa bağlı olmayan IP |
| EC2 | Durdurulmuş sunucu (disk ücreti sürer); 14 günde ort. CPU < %5 ve tepe < %20 olan sunucu |
| NAT Gateway | 14 günde iki yönde toplam < 1 GiB trafik |
| ALB / NLB / CLB | Kayıtlı hedefi olmayan veya 14 günde hiç trafik almayan load balancer |
| RDS | Durdurulmuş DB; 14 günde 0 bağlantı; 90 günden eski manuel snapshot |
| CloudWatch Logs | Saklama süresi (retention) olmayan, ≥ 1 GB log grubu |

Eşikler parametreyle değişir: `--days`, `--cpu-threshold`, `--snapshot-days`, `--min-log-gb`.
Ölçüm süresinden (`--days`) daha yeni kaynaklar, yeni başlatılmış sunucular dahil, boşta sayılmaz.

## Önemli not: tutarlar tahmindir

Aylık $ değerleri us-east-1 on-demand liste fiyatlarına göre **yaklaşık** hesaplanır (`PRICES` tablosu,
22.12.2026'da AWS'nin açık fiyat listesiyle karşılaştırıldı). Bir şeyi silmeden önce gerçek tutarı AWS Cost
Explorer'dan doğrulayın.

- Bölge farkı, Savings Plan / RI indirimi, ücretsiz kullanım ve vergi dahil değildir.
- `<=` işaretli tutarlar (snapshot ve loglar) üst sınırdır. Snapshot'lar artımlıdır, bu yüzden aynı diskin
  çok sayıda snapshot'ı varsa toplam gerçekten çok yüksek görünebilir.
- Fiyatı bilinmeyen kaynaklar tahmin edilmez, `?` gösterilir ve toplama girmez: tabloda olmayan sunucu tipleri,
  Windows ve spot sunucular, Aurora, SQL Server, Oracle.
- RDS için ayrıca satın alınan IOPS ve load balancer'ların genel IP ücreti dahil değildir.

## Test

```bash
pip install "moto[ec2,rds,elbv2,cloudwatch,logs]" pytest
cd tools/cost-audit && python -m pytest -q
```
Testler sahte bir AWS (moto) üzerinde çalışır; gerçek hesaba dokunmaz.
