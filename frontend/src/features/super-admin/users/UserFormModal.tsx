// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useState, type FormEvent } from 'react'
import Modal from '@/components/ui/Modal'
import Button from '@/components/ui/Button'
import { getOrganizationsApi, type ApiOrganization } from '@/lib/api/organizations'
import { createUserApi, getRolesApi, type ApiUser, type Role } from '@/lib/api/users'

const ROLE_LABELS: Record<string, string> = {
  org_admin: 'Organization Admin',
  teacher: 'Teacher',
  student: 'Student',
  superadmin: 'Super Admin',
}

interface UserFormModalProps {
  readonly open: boolean
  readonly onClose: () => void
  readonly onSaved: (user: ApiUser) => void
}

const inputClass =
  'w-full px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-800 focus:ring-2 focus:ring-brand-teal/20 focus:border-brand-teal outline-none'

export default function UserFormModal({ open, onClose, onSaved }: UserFormModalProps) {
  const [email, setEmail] = useState('')
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [phone, setPhone] = useState('')
  const [roleId, setRoleId] = useState('')
  const [organizationId, setOrganizationId] = useState('')
  const [roles, setRoles] = useState<Role[]>([])
  const [orgs, setOrgs] = useState<ApiOrganization[]>([])
  const [loadingOptions, setLoadingOptions] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const selectedRole = roles.find((role) => String(role.id) === roleId)
  const isSuperAdmin = selectedRole?.name === 'superadmin'

  useEffect(() => {
    let active = true
    Promise.all([getRolesApi(), getOrganizationsApi()])
      .then(([roleList, orgList]) => {
        if (!active) return
        setRoles(roleList.filter((r) => r.name in ROLE_LABELS))
        setOrgs(orgList.filter((o) => o.is_active !== false))
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : 'Failed to load form options.')
      })
      .finally(() => {
        if (active) setLoadingOptions(false)
      })
    return () => {
      active = false
    }
  }, [])

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    const trimmedEmail = email.trim()
    if (!trimmedEmail) {
      setError('Email is required.')
      return
    }
    if (!selectedRole || (!isSuperAdmin && !organizationId)) {
      setError('Role and organization are required.')
      return
    }
    setSaving(true)
    setError('')
    try {
      const user = await createUserApi({
        email: trimmedEmail,
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        phone_number: phone.trim(),
        profile_picture: null,
        role_id: Number(roleId),
        ...(!isSuperAdmin ? { organization_id: Number(organizationId) } : {}),
      })
      onSaved(user)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create user.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal open={open} onClose={() => { if (!saving) onClose() }} maxWidth="max-w-lg">
      <h2 className="text-lg font-bold text-slate-800 mb-4">New User</h2>
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="user-first-name" className="block text-sm font-medium text-slate-700 mb-1">
              First Name
            </label>
            <input
              id="user-first-name"
              type="text"
              value={firstName}
              onChange={(e) => setFirstName(e.target.value)}
              className={inputClass}
            />
          </div>
          <div>
            <label htmlFor="user-last-name" className="block text-sm font-medium text-slate-700 mb-1">
              Last Name
            </label>
            <input
              id="user-last-name"
              type="text"
              value={lastName}
              onChange={(e) => setLastName(e.target.value)}
              className={inputClass}
            />
          </div>
        </div>
        <div>
          <label htmlFor="user-email" className="block text-sm font-medium text-slate-700 mb-1">
            Email <span className="text-red-500">*</span>
          </label>
          <input
            id="user-email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className={inputClass}
            required
          />
        </div>
        <div>
          <label htmlFor="user-phone" className="block text-sm font-medium text-slate-700 mb-1">
            Phone Number
          </label>
          <input
            id="user-phone"
            type="text"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            className={inputClass}
          />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="user-role" className="block text-sm font-medium text-slate-700 mb-1">
              Role <span className="text-red-500">*</span>
            </label>
            <select
              id="user-role"
              value={roleId}
              onChange={(e) => {
                setRoleId(e.target.value)
                if (roles.find((role) => String(role.id) === e.target.value)?.name === 'superadmin') {
                  setOrganizationId('')
                }
              }}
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
          {!isSuperAdmin && <div>
            <label htmlFor="user-org" className="block text-sm font-medium text-slate-700 mb-1">
              Organization <span className="text-red-500">*</span>
            </label>
            <select
              id="user-org"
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
          </div>}
        </div>
        <p className="text-xs text-slate-500">
          {isSuperAdmin ? 'This gives platform-wide access without an organization. ' : ''}
          The user must accept their invitation and set their own password before signing in.
        </p>
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <div className="flex justify-end gap-3 pt-2">
          <Button type="button" variant="secondary" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button type="submit" loading={saving} loadingText="Creating...">
            Create User
          </Button>
        </div>
      </form>
    </Modal>
  )
}
