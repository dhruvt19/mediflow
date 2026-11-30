# Amazon Cognito user pool as the OIDC broker (AUD-038, reference
# architecture "Identity"):
# - MFA REQUIRED for every local identity (TOTP authenticator apps);
# - no self sign-up: administrators create accounts;
# - roles are Cognito groups that only administrators can change, never a
#   user-editable attribute;
# - one confidential app client for the Next.js BFF, Authorization Code flow
#   (with PKCE) only.
#
# NOT INTEGRATED: the application still authenticates with its own email +
# password login and HS256 JWTs (backend/app/api/v1/endpoints/auth.py,
# backend/app/security/jwt.py). Nothing in the code reads these tokens yet;
# see docs/operations/NFR_CHECKLIST.md (SSO/MFA) for the integration work.
# Federated users' MFA must be enforced at their upstream IdP: Cognito does
# not add a factor after a federated sign-in.

resource "aws_cognito_user_pool" "this" {
  name                = var.name
  deletion_protection = var.deletion_protection ? "ACTIVE" : "INACTIVE"

  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  mfa_configuration = "ON"
  software_token_mfa_configuration {
    enabled = true
  }

  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  password_policy {
    minimum_length                   = 14
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = true
    temporary_password_validity_days = 3
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  user_attribute_update_settings {
    attributes_require_verification_before_update = ["email"]
  }

  # Threat protection (compromised credentials, adaptive authentication)
  # needs the Plus feature plan; keep OFF unless that plan is bought.
  user_pool_add_ons {
    advanced_security_mode = var.advanced_security_mode
  }

  tags = var.tags
}

resource "aws_cognito_user_group" "roles" {
  for_each = toset(var.role_groups)

  user_pool_id = aws_cognito_user_pool.this.id
  name         = each.value
  description  = "MediFlow ${each.value} role (administrator-managed)"
}

resource "aws_cognito_user_pool_domain" "this" {
  domain       = var.domain_prefix
  user_pool_id = aws_cognito_user_pool.this.id
}

resource "aws_cognito_user_pool_client" "bff" {
  name         = "${var.name}-bff"
  user_pool_id = aws_cognito_user_pool.this.id

  generate_secret                      = true
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  supported_identity_providers         = ["COGNITO"]
  callback_urls                        = var.callback_urls
  logout_urls                          = var.logout_urls

  explicit_auth_flows           = ["ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  # Matches the API's ACCESS_TOKEN_EXPIRE_MINUTES default (30 min).
  access_token_validity  = 30
  id_token_validity      = 30
  refresh_token_validity = 12
  auth_session_validity  = 3

  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "hours"
  }

  read_attributes  = ["email", "email_verified", "name"]
  write_attributes = ["name"]
}
