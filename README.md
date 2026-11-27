# AWS FinOps Idle Resource Scanner

An automated serverless FinOps tool built with AWS Lambda, Amazon EventBridge, and Amazon SNS to detect unattached EBS volumes and unassociated Elastic IPs in `ap-southeast-2`, estimate monthly waste, and send email alerts when idle resources are found.

## Architecture & AWS Components

- **Lambda Function (`aws-finops-idle-scanner`):** Python 3.13 function (`scanner.py`) configured with a 30-second timeout to scan for idle EBS volumes and unassociated Elastic IPs and calculate estimated monthly waste (`estimated_monthly_waste_usd`).
- **IAM Role (`FinOpsScannerLambdaRole`):** Provides least-privilege read access to inspect EC2/EBS/Elastic IP resources and permission to publish notifications to Amazon SNS.
- **EventBridge Schedule (`daily-finops-idle-scan`):** Scheduled rule (`cron(0 9 * * ? *)`) in `ap-southeast-2` that triggers the Lambda scanner automatically once a day.
- **SNS Topic (`finops-idle-resource-alert`):** Sends an email notification whenever idle resources (`idle_ebs_count > 0` or `idle_eip_count > 0`) are detected, and skips sending emails when no idle resources exist.

## Project Structure

```text
.
├── scr/
│   └── scanner.py
└── README.md