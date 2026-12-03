output "instance_id" {
  description = "EC2 Instance ID"
  value       = aws_instance.app_server.id
}

output "public_ip" {
  description = "Public IPv4 address of the Antibiogram server"
  value       = aws_instance.app_server.public_ip
}

output "public_dns" {
  description = "Public DNS name of the Antibiogram server"
  value       = aws_instance.app_server.public_dns
}

output "application_url" {
  description = "Direct HTTP URL to access Antibiogram web tool"
  value       = "http://${aws_instance.app_server.public_ip}"
}
