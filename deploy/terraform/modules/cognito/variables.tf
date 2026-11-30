variable "name" {
  description = "User pool name, e.g. \"mediflow-staging\"."
  type        = string
}

variable "domain_prefix" {
  description = "Prefix of the Cognito hosted domain (<prefix>.auth.<region>.amazoncognito.com); globally unique."
  type        = string
}

variable "callback_urls" {
  description = "HTTPS redirect URIs of the BFF after sign-in."
  type        = list(string)

  validation {
    condition     = alltrue([for url in var.callback_urls : startswith(url, "https://")])
    error_message = "Callback URLs must use https."
  }
}

variable "logout_urls" {
  description = "HTTPS URIs the hosted UI may return to after sign-out."
  type        = list(string)

  validation {
    condition     = alltrue([for url in var.logout_urls : startswith(url, "https://")])
    error_message = "Logout URLs must use https."
  }
}

variable "role_groups" {
  description = "Administrator-managed groups mirroring MediFlow roles (backend/app/models/enums.py)."
  type        = list(string)
  default     = ["admin", "doctor"]
}

variable "advanced_security_mode" {
  description = "OFF, AUDIT or ENFORCED; AUDIT/ENFORCED need the Cognito Plus feature plan."
  type        = string
  default     = "OFF"

  validation {
    condition     = contains(["OFF", "AUDIT", "ENFORCED"], var.advanced_security_mode)
    error_message = "advanced_security_mode must be OFF, AUDIT or ENFORCED."
  }
}

variable "deletion_protection" {
  description = "Refuse user-pool deletion until turned off explicitly."
  type        = bool
  default     = true
}

variable "tags" {
  description = "Tags applied to the user pool."
  type        = map(string)
  default     = {}
}
