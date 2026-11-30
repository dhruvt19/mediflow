data "aws_region" "current" {}

output "user_pool_id" {
  description = "Cognito user pool ID."
  value       = aws_cognito_user_pool.this.id
}

output "issuer_url" {
  description = "OIDC issuer (iss claim) of tokens from this pool."
  value       = "https://cognito-idp.${data.aws_region.current.name}.amazonaws.com/${aws_cognito_user_pool.this.id}"
}

output "discovery_url" {
  description = "OpenID Connect discovery document URL."
  value       = "https://cognito-idp.${data.aws_region.current.name}.amazonaws.com/${aws_cognito_user_pool.this.id}/.well-known/openid-configuration"
}

output "hosted_ui_domain" {
  description = "Hosted UI / OAuth2 endpoints domain."
  value       = "${aws_cognito_user_pool_domain.this.domain}.auth.${data.aws_region.current.name}.amazoncognito.com"
}

output "bff_client_id" {
  description = "App client ID of the BFF (public value)."
  value       = aws_cognito_user_pool_client.bff.id
}

output "bff_client_secret" {
  description = "App client secret of the BFF; store it in Secrets Manager before integrating."
  value       = aws_cognito_user_pool_client.bff.client_secret
  sensitive   = true
}
