variable "aws_region" {
  description = "AWS region for the tropical greenhouse infrastructure"
  type        = string
  default     = "il-central-1"
}

variable "key_name" {
  description = "Existing EC2 Key Pair name in AWS"
  type        = string
  default     = "tropical-greenhouse-key"
}

variable "instance_type" {
  description = "EC2 instance type for the greenhouse platform host"
  type        = string
  default     = "t3.micro"
}
