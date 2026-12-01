# Política separada para no agotar el tamaño de la política de despliegue existente.
# Bootstrap por un operador autorizado; el rol OIDC no recibe permiso para autoampliarla.
data "aws_iam_policy_document" "despliegue_athena" {
  statement {
    sid = "IamEtapaPublicacion"
    actions = [
      "iam:CreateRole", "iam:DeleteRole", "iam:UpdateRole", "iam:UpdateAssumeRolePolicy",
      "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:TagRole", "iam:UntagRole",
    ]
    resources = ["arn:aws:iam::${local.cuenta}:role/pipeline-fondos-publicacion-lambda"]
  }

  statement {
    sid       = "IamLogsPublicacion"
    actions   = ["iam:AttachRolePolicy", "iam:DetachRolePolicy"]
    resources = ["arn:aws:iam::${local.cuenta}:role/pipeline-fondos-publicacion-lambda"]
    condition {
      test     = "ArnEquals"
      variable = "iam:PolicyARN"
      values   = ["arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"]
    }
  }

  statement {
    sid = "CatalogoFondos"
    actions = [
      "glue:GetDatabase", "glue:CreateDatabase", "glue:UpdateDatabase", "glue:DeleteDatabase",
      "glue:GetTable", "glue:CreateTable", "glue:UpdateTable", "glue:DeleteTable",
      "glue:GetTags", "glue:TagResource", "glue:UntagResource",
    ]
    resources = [local.catalogo_glue_arn, local.base_glue_arn, local.tabla_glue_arn]
  }

  statement {
    sid = "WorkgroupFondos"
    actions = [
      "athena:CreateWorkGroup", "athena:GetWorkGroup", "athena:UpdateWorkGroup",
      "athena:DeleteWorkGroup", "athena:ListTagsForResource", "athena:TagResource", "athena:UntagResource",
    ]
    resources = ["arn:aws:athena:${var.region}:${local.cuenta}:workgroup/${local.workgroup_fondos}"]
  }
}

resource "aws_iam_policy" "despliegue_athena" {
  name        = "pipeline-fondos-despliegue-athena"
  description = "Permisos acotados de despliegue de la cuarta etapa y su catalogo"
  policy      = data.aws_iam_policy_document.despliegue_athena.json
}

resource "aws_iam_role_policy_attachment" "despliegue_athena" {
  role       = data.aws_iam_role.despliegue.name
  policy_arn = aws_iam_policy.despliegue_athena.arn
}
