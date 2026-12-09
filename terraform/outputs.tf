output "instance_id" {
  description = "ID of the EC2 greenhouse host instance"
  value       = aws_instance.greenhouse_host.id
}

output "instance_public_ip" {
  description = "Public IPv4 address of the EC2 greenhouse host instance"
  value       = aws_instance.greenhouse_host.public_ip
}

output "instance_private_ip" {
  description = "Private IPv4 address of the EC2 greenhouse host instance"
  value       = aws_instance.greenhouse_host.private_ip
}
