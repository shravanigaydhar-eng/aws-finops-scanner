import json
import os
from datetime import datetime, timezone
import boto3
from botocore.exceptions import ClientError

EBS_PRICE_PER_GB = {
    "gp3": float(os.getenv("PRICE_GP3", "0.08")),
    "gp2": float(os.getenv("PRICE_GP2", "0.10")),
    "io1": float(os.getenv("PRICE_IO1", "0.125")),
    "io2": float(os.getenv("PRICE_IO2", "0.125")),
    "st1": float(os.getenv("PRICE_ST1", "0.045")),
    "sc1": float(os.getenv("PRICE_SC1", "0.015")),
    "standard": float(os.getenv("PRICE_STANDARD", "0.05")),
}
EIP_HOURLY_RATE = float(os.getenv("PRICE_EIP_HOURLY", "0.005"))
HOURS_PER_MONTH = 730


def get_tag_value(tags, key="Name", default="N/A"):
    if not tags:
        return default
    for tag in tags:
        if tag.get("Key") == key:
            return tag.get("Value", default)
    return default


def scan_region(region):
    ec2 = boto3.client("ec2", region_name=region)
    idle_volumes = []
    idle_eips = []

    paginator = ec2.get_paginator("describe_volumes")
    for page in paginator.paginate(
        Filters=[{"Name": "status", "Values": ["available"]}]
    ):
        for vol in page.get("Volumes", []):
            vol_type = vol.get("VolumeType", "gp3")
            size_gb = vol.get("Size", 0)
            rate = EBS_PRICE_PER_GB.get(vol_type, 0.08)
            est_monthly = round(size_gb * rate, 2)

            idle_volumes.append(
                {
                    "Region": region,
                    "VolumeId": vol["VolumeId"],
                    "Name": get_tag_value(vol.get("Tags")),
                    "SizeGiB": size_gb,
                    "VolumeType": vol_type,
                    "AvailabilityZone": vol.get("AvailabilityZone"),
                    "CreateTime": vol["CreateTime"].isoformat(),
                    "EstimatedMonthlyCostUSD": est_monthly,
                }
            )

    addresses = ec2.describe_addresses().get("Addresses", [])
    for addr in addresses:
        if "AssociationId" not in addr:
            est_monthly = round(EIP_HOURLY_RATE * HOURS_PER_MONTH, 2)
            idle_eips.append(
                {
                    "Region": region,
                    "AllocationId": addr.get("AllocationId", "N/A"),
                    "PublicIp": addr.get("PublicIp", "N/A"),
                    "Name": get_tag_value(addr.get("Tags")),
                    "EstimatedMonthlyCostUSD": est_monthly,
                }
            )

    return idle_volumes, idle_eips


def format_report(all_volumes, all_eips, total_savings):
    lines = [
        "AWS FinOps Idle Resource Scan Report",
        f"Timestamp (UTC): {datetime.now(timezone.utc).isoformat()}",
        f"Total Idle EBS Volumes: {len(all_volumes)}",
        f"Total Unassociated Elastic IPs: {len(all_eips)}",
        f"Estimated Monthly Waste: ${total_savings:.2f}",
        "",
    ]

    if all_volumes:
        lines.append("--- Unattached EBS Volumes ---")
        for v in all_volumes:
            lines.append(
                f"• [{v['Region']}] {v['VolumeId']} ({v['Name']}) | "
                f"{v['SizeGiB']} GiB {v['VolumeType']} | ~${v['EstimatedMonthlyCostUSD']}/mo"
            )
        lines.append("")

    if all_eips:
        lines.append("--- Unassociated Elastic IPs ---")
        for ip in all_eips:
            lines.append(
                f"• [{ip['Region']}] {ip['PublicIp']} ({ip['AllocationId']}, Name: {ip['Name']}) | "
                f"~${ip['EstimatedMonthlyCostUSD']}/mo"
            )
        lines.append("")

    return "\n".join(lines)


def lambda_handler(event, context):
    regions_env = os.getenv("TARGET_REGIONS", "ap-south-1")
    regions = [r.strip() for r in regions_env.split(",") if r.strip()]
    sns_topic_arn = os.getenv("SNS_TOPIC_ARN", "")

    all_volumes = []
    all_eips = []
    errors = []

    for region in regions:
        try:
            vols, eips = scan_region(region)
            all_volumes.extend(vols)
            all_eips.extend(eips)
        except ClientError as exc:
            errors.append({"Region": region, "Error": str(exc)})

    total_savings = round(
        sum(v["EstimatedMonthlyCostUSD"] for v in all_volumes)
        + sum(ip["EstimatedMonthlyCostUSD"] for ip in all_eips),
        2,
    )

    summary = {
        "idle_ebs_count": len(all_volumes),
        "idle_eip_count": len(all_eips),
        "estimated_monthly_waste_usd": total_savings,
        "idle_ebs_volumes": all_volumes,
        "idle_elastic_ips": all_eips,
        "errors": errors,
    }

    print(json.dumps(summary))

    if (all_volumes or all_eips) and sns_topic_arn:
        sns = boto3.client("sns")
        sns.publish(
            TopicArn=sns_topic_arn,
            Subject=f"[FinOps Alert] ${total_savings:.2f}/mo in Idle AWS Resources Found",
            Message=format_report(all_volumes, all_eips, total_savings),
        )

    return {
        "statusCode": 200,
        "body": json.dumps(summary),
    }


if __name__ == "__main__":
    print(json.dumps(lambda_handler({}, None), indent=2))