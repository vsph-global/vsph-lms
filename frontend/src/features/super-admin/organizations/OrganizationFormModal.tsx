// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { useState, type FormEvent } from 'react'
import Modal from '@/components/ui/Modal'
import Button from '@/components/ui/Button'
import {
  createOrganizationApi,
  updateOrganizationApi,
  type ApiOrganization,
} from '@/lib/api/organizations'
import { DEFAULT_THEME } from '@/lib/theme'

interface OrganizationFormModalProps {
  readonly open: boolean
  readonly initial: ApiOrganization | null
  readonly onClose: () => void
  readonly onSaved: (org: ApiOrganization) => void
}

const inputClass =
  'w-full px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-800 focus:ring-2 focus:ring-brand-teal/20 focus:border-brand-teal outline-none'

export default function OrganizationFormModal({
  open,
  initial,
  onClose,
  onSaved,
}: OrganizationFormModalProps) {
  const [name, setName] = useState(initial?.name ?? '')
  const [code, setCode] = useState(initial?.code ?? '')
  const [contactEmail, setContactEmail] = useState(initial?.contact_email ?? '')
  const [contactPhone, setContactPhone] = useState(initial?.contact_phone ?? '')
  const [industry, setIndustry] = useState(initial?.industry ?? '')
  const [orgAdminEmail, setOrgAdminEmail] = useState('')
  const [orgAdminPassword, setOrgAdminPassword] = useState('')
  const [primaryColor, setPrimaryColor] = useState<string>(initial?.primary_color || DEFAULT_THEME.primary)
  const [accentColor, setAccentColor] = useState<string>(initial?.accent_color || DEFAULT_THEME.accent)
  const [isActive, setIsActive] = useState(initial?.is_active ?? true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    const trimmedName = name.trim()
    const trimmedEmail = contactEmail.trim()
    const trimmedAdminEmail = orgAdminEmail.trim()
    const adminPassword = orgAdminPassword
    if (!trimmedName) {
      setError('Name is required.')
      return
    }
    if (!trimmedEmail) {
      setError('Contact email is required.')
      return
    }
    if (!initial && !trimmedAdminEmail) {
      setError('Organization admin email is required.')
      return
    }
    if (!initial && adminPassword && adminPassword.length < 8) {
      setError('Organization admin password must be at least 8 characters long.')
      return
    }

    setSaving(true)
    setError('')
    try {
      const shared = {
        name: trimmedName,
        code: code.trim(),
        contact_email: trimmedEmail,
        contact_phone: contactPhone.trim(),
        industry: industry.trim(),
        primary_color: primaryColor,
        accent_color: accentColor,
      }
      const saved = initial
        ? await updateOrganizationApi(String(initial.id), { ...shared, is_active: isActive })
        : await createOrganizationApi({
            ...shared,
            org_admin_email: trimmedAdminEmail,
            ...(adminPassword ? { org_admin_password: adminPassword } : {}),
            is_active: isActive,
          })
      onSaved(saved)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save organization.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal open={open} onClose={onClose} maxWidth="max-w-lg">
      <h2 className="text-lg font-bold text-slate-800 mb-4">
        {initial ? 'Edit Organization' : 'New Organization'}
      </h2>
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label htmlFor="org-name" className="block text-sm font-medium text-slate-700 mb-1">
            Name <span className="text-red-500">*</span>
          </label>
          <input
            id="org-name"
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className={inputClass}
            required
          />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="org-code" className="block text-sm font-medium text-slate-700 mb-1">
              Code
            </label>
            <input
              id="org-code"
              type="text"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              className={inputClass}
            />
          </div>
          <div>
            <label htmlFor="org-industry" className="block text-sm font-medium text-slate-700 mb-1">
              Industry
            </label>
            <input
              id="org-industry"
              type="text"
              value={industry}
              onChange={(e) => setIndustry(e.target.value)}
              className={inputClass}
            />
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="org-contact-email" className="block text-sm font-medium text-slate-700 mb-1">
              Contact Email <span className="text-red-500">*</span>
            </label>
            <input
              id="org-contact-email"
              type="email"
              value={contactEmail}
              onChange={(e) => setContactEmail(e.target.value)}
              className={inputClass}
              required
            />
          </div>
          <div>
            <label htmlFor="org-contact-phone" className="block text-sm font-medium text-slate-700 mb-1">
              Contact Phone
            </label>
            <input
              id="org-contact-phone"
              type="text"
              value={contactPhone}
              onChange={(e) => setContactPhone(e.target.value)}
              className={inputClass}
            />
          </div>
        </div>
        {!initial && (
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="org-admin-email" className="block text-sm font-medium text-slate-700 mb-1">
                Organization Admin Email <span className="text-red-500">*</span>
              </label>
              <input
                id="org-admin-email"
                type="email"
                value={orgAdminEmail}
                onChange={(e) => setOrgAdminEmail(e.target.value)}
                className={inputClass}
                required
              />
              <p className="text-xs text-slate-500 mt-1">
                The organization admin's login email.
              </p>
            </div>
            <div>
              <label htmlFor="org-admin-password" className="block text-sm font-medium text-slate-700 mb-1">
                Organization Admin Password
              </label>
              <input
                id="org-admin-password"
                type="password"
                value={orgAdminPassword}
                onChange={(e) => setOrgAdminPassword(e.target.value)}
                className={inputClass}
                minLength={8}
                autoComplete="new-password"
              />
              <p className="text-xs text-slate-500 mt-1">
                For a new admin only. They must change it on first sign-in. Leave blank to send an invite link instead.
              </p>
            </div>
          </div>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="org-primary-color" className="block text-sm font-medium text-slate-700 mb-1">
              Primary Colour
            </label>
            <input
              id="org-primary-color"
              type="color"
              value={primaryColor}
              onChange={(e) => setPrimaryColor(e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-300 bg-white p-1"
            />
          </div>
          <div>
            <label htmlFor="org-accent-color" className="block text-sm font-medium text-slate-700 mb-1">
              Accent Colour
            </label>
            <input
              id="org-accent-color"
              type="color"
              value={accentColor}
              onChange={(e) => setAccentColor(e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-300 bg-white p-1"
            />
          </div>
        </div>
        <label className="flex items-center gap-2 text-sm font-medium text-slate-700">
          <input
            type="checkbox"
            checked={isActive}
            onChange={(e) => setIsActive(e.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-brand-teal focus:ring-brand-teal"
          />
          Active
        </label>
        {error && (
          <p role="alert" className="text-sm text-red-600">
            {error}
          </p>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button type="submit" loading={saving} loadingText="Saving...">
            {initial ? 'Save Changes' : 'Create Organization'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
