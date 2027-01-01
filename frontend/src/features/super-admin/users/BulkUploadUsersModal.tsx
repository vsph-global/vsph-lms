// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useState, type FormEvent } from 'react'
import Modal from '@/components/ui/Modal'
import Button from '@/components/ui/Button'
import FileDropZone from '@/features/institute-admin/people/components/FileDropZone'
import { showToast } from '@/lib/toastApi'
import { getOrganizationsApi, type ApiOrganization } from '@/lib/api/organizations'
import { bulkUploadUsersApi, getRolesApi, type BulkUploadUsersResponse, type Role } from '@/lib/api/users'

const ROLE_LABELS: Record<string, string> = {
  org_admin: 'Organization Admin',
  teacher: 'Teacher',
  student: 'Student',
}

const SAMPLE_CSV_ROWS = [
  'email,first_name,last_name,phone_number',
  'john@acme.edu,John,Doe,9876543210',
  'jane@acme.edu,Jane,Smith,9876543211',
].join('\n')
const SAMPLE_CSV = `data:text/csv;charset=utf-8,${encodeURIComponent(SAMPLE_CSV_ROWS)}`

const inputClass =
  'w-full px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-800 focus:ring-2 focus:ring-brand-teal/20 focus:border-brand-teal outline-none'

interface BulkUploadUsersModalProps {
  readonly open: boolean
  readonly onClose: () => void
  readonly onUploaded: () => void
}

export default function BulkUploadUsersModal({
  open,
  onClose,
  onUploaded,
}: BulkUploadUsersModalProps) {
  const [file, setFile] = useState<File | null>(null)
  const [roleId, setRoleId] = useState('')
  const [organizationId, setOrganizationId] = useState('')
  const [roles, setRoles] = useState<Role[]>([])
  const [orgs, setOrgs] = useState<ApiOrganization[]>([])
  const [loadingOptions, setLoadingOptions] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [result, setResult] = useState<BulkUploadUsersResponse | null>(null)
  const delivery = result?.invitation_delivery

  useEffect(() => {
    let active = true
    Promise.all([getRolesApi(), getOrganizationsApi()])
      .then(([roleList, orgList]) => {
        if (!active) return
        setRoles(roleList.filter((r) => r.name in ROLE_LABELS))
        setOrgs(orgList.filter((o) => o.is_active !== false))
      })
      .catch((err) => {
        if (active) {
          showToast(err instanceof Error ? err.message : 'Failed to load form options.', 'error')
        }
      })
      .finally(() => {
        if (active) setLoadingOptions(false)
      })
    return () => {
      active = false
    }
  }, [])

  const handleClose = () => {
    if (uploading) return
    setFile(null)
    if (result) onUploaded()
    else onClose()
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (!file || !roleId || !organizationId) {
      showToast('Select a file, role and organization.', 'warning')
      return
    }
    setUploading(true)
    try {
      const res = await bulkUploadUsersApi(file, Number(roleId), Number(organizationId))
      const report = res.invitation_delivery
      const created = `${res.created_count} ${res.created_count === 1 ? 'user' : 'users'} created.`
      if (!report || report.failed_count > 0) {
        setResult(res)
        showToast(`${created} ${report
          ? `${report.failed_count} invitation(s) could not be sent.`
          : 'Invitation delivery could not be verified.'}`, 'warning')
      } else {
        showToast(`${created} ${report.accepted_count} invitation(s) accepted for delivery.`, 'success')
        onUploaded()
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Bulk upload failed.', 'error')
    } finally {
      setUploading(false)
    }
  }

  return (
    <Modal open={open} onClose={handleClose} maxWidth="max-w-md">
      <h2 className="text-base font-bold text-slate-800 mb-1">Bulk Upload Users</h2>
      {result ? (
        <div className="space-y-4" role="status">
          <p className="text-sm text-slate-700">{result.created_count} user(s) created.</p>
          {delivery ? (
            <>
              <p className="text-sm text-slate-700">
                {delivery.accepted_count} invitation(s) accepted for delivery. {delivery.failed_count} could not be sent.
              </p>
              <ul className="max-h-40 overflow-y-auto list-disc pl-5 text-sm text-slate-700">
                {delivery.failed_users.map((user) => <li key={user.id}>{user.email}</li>)}
              </ul>
            </>
          ) : <p className="text-sm text-amber-700">Invitation delivery could not be verified.</p>}
          <p className="text-sm text-slate-600">The accounts already exist. Open affected users in the directory and choose Reinvite; do not upload them again.</p>
          <div className="flex justify-end"><Button onClick={handleClose}>Done</Button></div>
        </div>
      ) : <>
      <p className="text-xs text-slate-500 mb-1">
        Accepted columns: <span className="font-mono">email, first_name, last_name, phone_number</span>
      </p>
      <a
        href={SAMPLE_CSV}
        download="users_template.csv"
        className="text-xs text-brand-teal hover:underline font-medium mb-4 inline-block"
      >
        Download sample CSV
      </a>

      <form onSubmit={handleSubmit} className="space-y-4">
        <FileDropZone file={file} onFileChange={setFile} />

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="bulk-role" className="block text-sm font-medium text-slate-700 mb-1">
              Role <span className="text-red-500">*</span>
            </label>
            <select
              id="bulk-role"
              value={roleId}
              onChange={(e) => setRoleId(e.target.value)}
              className={inputClass}
              disabled={loadingOptions}
              required
            >
              <option value="">Select a role</option>
              {roles.map((role) => (
                <option key={role.id} value={role.id}>
                  {ROLE_LABELS[role.name] ?? role.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="bulk-org" className="block text-sm font-medium text-slate-700 mb-1">
              Organization <span className="text-red-500">*</span>
            </label>
            <select
              id="bulk-org"
              value={organizationId}
              onChange={(e) => setOrganizationId(e.target.value)}
              className={inputClass}
              disabled={loadingOptions}
              required
            >
              <option value="">Select an organization</option>
              {orgs.map((org) => (
                <option key={org.id} value={org.id}>
                  {org.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex gap-3 pt-1">
          <Button variant="secondary" fullWidth onClick={handleClose} disabled={uploading}>
            Cancel
          </Button>
          <Button
            type="submit"
            fullWidth
            disabled={!file || loadingOptions}
            loading={uploading}
            loadingText="Uploading..."
          >
            Upload
          </Button>
        </div>
      </form>
      </>}
    </Modal>
  )
}
