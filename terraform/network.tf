resource "aws_vpc" "greenhouse" {
  cidr_block           = "10.10.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true

  tags = {
    Name = "tropical-greenhouse-vpc"
  }
}

resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.greenhouse.id
  cidr_block              = "10.10.1.0/24"
  map_public_ip_on_launch = true

  tags = {
    Name = "tropical-greenhouse-public-subnet"
  }
}

resource "aws_internet_gateway" "greenhouse" {
  vpc_id = aws_vpc.greenhouse.id

  tags = {
    Name = "tropical-greenhouse-igw"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.greenhouse.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.greenhouse.id
  }

  tags = {
    Name = "tropical-greenhouse-public-rt"
  }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

resource "aws_security_group" "greenhouse_host" {
  name        = "tropical-greenhouse-host-sg"
  description = "Allow SSH and HTTP access to the greenhouse host"
  vpc_id      = aws_vpc.greenhouse.id

  ingress {
    description = "SSH access"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description = "HTTP access"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    description = "Allow all outbound traffic"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "tropical-greenhouse-host-sg"
  }
}
