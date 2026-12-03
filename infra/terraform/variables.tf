variable "aws_region" {
  type        = string
  description = "AWS deployment region (e.g. eu-west-1, af-south-1, us-east-1)"
  default     = "eu-west-1"
}

variable "instance_type" {
  type        = string
  description = "EC2 instance type for single-VM host"
  default     = "t3.small"
}

variable "key_name" {
  type        = string
  description = "Name of existing EC2 Key Pair for SSH access"
  default     = ""
}

variable "admin_ssh_cidr" {
  type        = string
  description = "Restricted IPv4 CIDR allowed for SSH access. MUST NOT be 0.0.0.0/0."

  validation {
    condition     = var.admin_ssh_cidr != "0.0.0.0/0"
    error_message = "Security constraint violation: SSH access cannot be open to 0.0.0.0/0. Specify a restricted admin CIDR (e.g., '197.210.0.1/32')."
  }
}

variable "environment" {
  type        = string
  description = "Deployment environment tag"
  default     = "production"
}
