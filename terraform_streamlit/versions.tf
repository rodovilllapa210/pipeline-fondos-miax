terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
  # Configuración parcial: indicar el bucket de estado existente al inicializar.
  backend "s3" {
    key          = "fund-intelligence/terraform.tfstate"
    region       = "eu-west-3"
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Proyecto = "fund-intelligence", GestionadoPor = "terraform-streamlit" }
  }
}
