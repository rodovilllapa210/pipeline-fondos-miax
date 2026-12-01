variable "region" {
  type    = string
  default = "eu-west-3"
  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z]+)+-[0-9]+$", var.region))
    error_message = "Indicar una región AWS válida."
  }
}
variable "vpc_id" {
  description = "VPC existente, verificada por el operador."
  type        = string
}
variable "subnet_id" {
  description = "Subred pública existente con ruta a Internet, dentro de vpc_id."
  type        = string
}
variable "ssh_key_name" {
  description = "Nombre de un key pair EC2 ya existente. Nunca la clave privada."
  type        = string
}
variable "ssh_cidr" {
  description = "Única IPv4 autorizada a SSH, expresada como /32."
  type        = string
  validation {
    condition     = can(cidrnetmask(var.ssh_cidr)) && can(regex("/32$", var.ssh_cidr))
    error_message = "SSH requiere una IPv4 autorizada con máscara /32."
  }
}
variable "instance_type" {
  type    = string
  default = "t3.small"
  validation {
    condition     = contains(["t3.small", "t3a.small"], var.instance_type)
    error_message = "Utilizar t3.small o t3a.small, x86_64 con 2 GiB de RAM."
  }
}
variable "bucket" {
  type    = string
  default = "miax14-pipeline-fondos"
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.bucket))
    error_message = "Indicar solo el nombre del bucket."
  }
}
variable "database" {
  type    = string
  default = "pipeline_fondos"
  validation {
    condition     = can(regex("^[a-z][a-z0-9_]*$", var.database))
    error_message = "Nombre de base de datos no válido."
  }
}
variable "table" {
  type    = string
  default = "fondos_kid"
  validation {
    condition     = can(regex("^[a-z][a-z0-9_]*$", var.table))
    error_message = "Nombre de tabla no válido."
  }
}
variable "workgroup" {
  type    = string
  default = "pipeline-fondos"
  validation {
    condition     = can(regex("^[a-zA-Z0-9._-]{1,128}$", var.workgroup))
    error_message = "Nombre de workgroup no válido."
  }
}
