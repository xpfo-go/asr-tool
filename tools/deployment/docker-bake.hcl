variable "IMAGE" {
  default = "asr-tool:local"
}

group "default" {
  targets = ["auto", "cpu", "nvidia"]
}

target "auto" {
  context = "."
  dockerfile = "tools/deployment/Dockerfile"
  target = "auto"
  platforms = ["linux/amd64", "linux/arm64"]
  tags = [IMAGE]
}

target "cpu" {
  inherits = ["auto"]
  target = "cpu"
  tags = ["${IMAGE}-cpu"]
}

target "nvidia" {
  inherits = ["auto"]
  platforms = ["linux/amd64"]
  target = "nvidia"
  tags = ["${IMAGE}-nvidia"]
}
