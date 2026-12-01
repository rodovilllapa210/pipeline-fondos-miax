data "aws_caller_identity" "actual" {}
data "aws_subnet" "seleccionada" {
  id = var.subnet_id
}
data "aws_ssm_parameter" "ami" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

resource "aws_security_group" "dashboard" {
  name_prefix = "fund-intelligence-"
  description = "Demo academica HTTP y SSH restringido"
  vpc_id      = var.vpc_id
}
resource "aws_vpc_security_group_ingress_rule" "web" {
  security_group_id = aws_security_group.dashboard.id
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 8501
  to_port           = 8501
  ip_protocol       = "tcp"
  description       = "HTTP temporal para la demostracion academica"
}
resource "aws_vpc_security_group_ingress_rule" "ssh" {
  security_group_id = aws_security_group.dashboard.id
  cidr_ipv4         = var.ssh_cidr
  from_port         = 22
  to_port           = 22
  ip_protocol       = "tcp"
}
resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.dashboard.id
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
  description       = "AWS y repositorios de paquetes por HTTPS"
}

resource "aws_instance" "dashboard" {
  ami                         = data.aws_ssm_parameter.ami.value
  instance_type               = var.instance_type
  subnet_id                   = var.subnet_id
  associate_public_ip_address = true
  vpc_security_group_ids      = [aws_security_group.dashboard.id]
  key_name                    = var.ssh_key_name
  iam_instance_profile        = aws_iam_instance_profile.dashboard.name
  user_data                   = replace(file("${path.module}/user_data.sh"), "\r\n", "\n")
  user_data_replace_on_change = true
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 12
    encrypted             = true
    delete_on_termination = true
  }
  credit_specification {
    cpu_credits = "standard"
  }
  lifecycle {
    precondition {
      condition     = data.aws_subnet.seleccionada.vpc_id == var.vpc_id
      error_message = "La subred no pertenece a la VPC indicada."
    }
  }
  tags = { Name = "fund-intelligence" }
}
