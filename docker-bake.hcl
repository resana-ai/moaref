# docker buildx bake — every image of the product, multi-arch, with SBOM and provenance.
# Native CI exports each Next image by digest before assigning the joint version tag.
variable "NATIVE_BY_DIGEST" { default = "false" }
variable "TAG" { default = "dev" }
variable "REGISTRY" { default = "ghcr.io/resana-ai/moaref" }
variable "MIRROR" { default = "docker.io" }
# extra CA certificates for downloads during the build (a TLS-intercepting proxy); empty: none
variable "CA_BUNDLE" { default = "deploy/docker/no-extra-ca.pem" }

group "default" { targets = ["api", "share", "web"] }

target "_python" {
  dockerfile = "deploy/docker/python.Dockerfile"
  platforms  = ["linux/amd64", "linux/arm64"]
  attest     = ["type=provenance,mode=max", "type=sbom"]
  args       = { MIRROR = MIRROR }
  secret     = ["type=file,id=ca_bundle,src=${CA_BUNDLE}"]
}

target "_next" {
  dockerfile = "deploy/docker/next.Dockerfile"
  platforms  = ["linux/amd64", "linux/arm64"]
  attest     = ["type=provenance,mode=max", "type=sbom"]
  args       = { MIRROR = MIRROR }
  secret     = ["type=file,id=ca_bundle,src=${CA_BUNDLE}"]
}

target "api" {
  inherits = ["_python"]
  args     = { APP = "api" }
  tags     = ["${REGISTRY}/api:${TAG}"]
}

# moaref-share: short links, cards and QR codes (the worker and the CronJobs reuse the api image)
target "share" {
  inherits = ["_python"]
  args     = { APP = "share" }
  tags     = ["${REGISTRY}/share:${TAG}"]
}

target "web" {
  inherits = ["_next"]
  args     = { APP = "web" }
  tags     = NATIVE_BY_DIGEST == "true" ? [] : ["${REGISTRY}/web:${TAG}"]
}
