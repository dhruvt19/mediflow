output "file_system_id" {
  description = "EFS file system ID."
  value       = aws_efs_file_system.this.id
}

output "file_system_arn" {
  description = "EFS file system ARN (AWS Backup selection, task-role policy)."
  value       = aws_efs_file_system.this.arn
}

output "patient_files_access_point_id" {
  description = "Access point for FILE_STORAGE_ROOT."
  value       = aws_efs_access_point.patient_files.id
}

output "patient_files_access_point_arn" {
  description = "ARN of the patient-files access point."
  value       = aws_efs_access_point.patient_files.arn
}

output "models_access_point_id" {
  description = "Access point for the model cache."
  value       = aws_efs_access_point.models.id
}

output "models_access_point_arn" {
  description = "ARN of the model-cache access point."
  value       = aws_efs_access_point.models.arn
}

output "security_group_id" {
  description = "Security group of the mount targets."
  value       = aws_security_group.this.id
}
