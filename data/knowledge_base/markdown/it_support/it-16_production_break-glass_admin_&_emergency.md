# Production Break-Glass Admin & Emergency Recovery Runbook

- **Document ID**: `IT-16`
- **Domain**: IT Support
- **Category**: Privileged Access & Security (Restricted)
- **Allowed Roles**: `it_admin`
- **Keywords**: break-glass admin, emergency okta super admin, pam vault rotation, incident commander bridge, privileged admin runbook, root recovery procedure

## Policy & Procedure Details
CONFIDENTIAL — IT ADMINISTRATORS & SECOPS ONLY. Emergency break-glass access to production Okta Super Admin or AWS Organization Root accounts is governed by dual-custody Privileged Access Management (CyberArk PAM Vault). Activation requires: (1) an active SEV-1 incident ticket opened by the on-call Incident Commander, (2) simultaneous YubiKey hardware MFA approval from two Tier-3 IT Admins on the #secops-breakglass bridge, and (3) time-bound session leases capped at 2 hours maximum. All break-glass credentials auto-rotate within 15 minutes of session check-in and generate immutable SIEM audit logs reviewed by the CISO within 24 hours.

## Frequently Asked Questions
- *What is the dual-custody procedure for emergency break-glass Okta Super Admin access?*
- *How long is a break-glass privileged session lease valid before auto-rotation?*
- *Who reviews immutable SIEM audit logs after a break-glass incident?*
