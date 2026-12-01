output "instance_id" {
  value = aws_instance.dashboard.id
}
output "public_ip" {
  value = aws_instance.dashboard.public_ip
}
output "public_url" {
  value = "http://${aws_instance.dashboard.public_ip}:8501"
}
output "app_environment" {
  description = "Solo configuración no secreta para /etc/fund-intelligence.env."
  value       = "FUND_REGION=${var.region}\nFUND_DATABASE=${var.database}\nFUND_TABLE=${var.table}\nFUND_WORKGROUP=${var.workgroup}\nFUND_DEMO=0\n"
}
