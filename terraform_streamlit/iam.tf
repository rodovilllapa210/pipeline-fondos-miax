locals {
  cuenta     = data.aws_caller_identity.actual.account_id
  glue_raiz  = "arn:aws:glue:${var.region}:${local.cuenta}:catalog"
  glue_base  = "arn:aws:glue:${var.region}:${local.cuenta}:database/${var.database}"
  glue_tabla = "arn:aws:glue:${var.region}:${local.cuenta}:table/${var.database}/${var.table}"
  workgroup  = "arn:aws:athena:${var.region}:${local.cuenta}:workgroup/${var.workgroup}"
  bucket     = "arn:aws:s3:::${var.bucket}"
}
data "aws_iam_policy_document" "asumir_ec2" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}
resource "aws_iam_role" "dashboard" {
  name_prefix        = "fund-intelligence-"
  assume_role_policy = data.aws_iam_policy_document.asumir_ec2.json
}
resource "aws_iam_instance_profile" "dashboard" {
  name_prefix = "fund-intelligence-"
  role        = aws_iam_role.dashboard.name
}
data "aws_iam_policy_document" "dashboard" {
  statement {
    sid = "ConsultarWorkgroup"
    actions = [
      "athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults",
      "athena:StopQueryExecution", "athena:GetWorkGroup",
    ]
    resources = [local.workgroup]
  }
  statement {
    actions   = ["athena:GetDataCatalog"]
    resources = ["arn:aws:athena:${var.region}:${local.cuenta}:datacatalog/AwsDataCatalog"]
  }
  statement {
    actions   = ["glue:GetDatabase", "glue:GetTable", "glue:GetPartitions", "glue:GetPartition", "glue:BatchGetPartition"]
    resources = [local.glue_raiz, local.glue_base, local.glue_tabla]
  }
  statement {
    actions   = ["s3:GetBucketLocation"]
    resources = [local.bucket]
  }
  statement {
    actions   = ["s3:ListBucket", "s3:ListBucketMultipartUploads"]
    resources = [local.bucket]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["curated/fondos/", "curated/fondos/*", "athena-results/", "athena-results/*"]
    }
  }
  statement {
    actions   = ["s3:GetObject"]
    resources = ["${local.bucket}/curated/fondos/*", "${local.bucket}/athena-results/*"]
  }
  statement {
    actions   = ["s3:PutObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"]
    resources = ["${local.bucket}/athena-results/*"]
  }
}
resource "aws_iam_role_policy" "dashboard" {
  name   = "consulta-athena-limitada"
  role   = aws_iam_role.dashboard.id
  policy = data.aws_iam_policy_document.dashboard.json
}
