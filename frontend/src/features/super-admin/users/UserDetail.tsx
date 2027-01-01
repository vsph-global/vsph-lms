// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Mail, Pencil, Trash2 } from 'lucide-react'
import PageCard from '@/components/ui/PageCard'
import Button from '@/components/ui/Button'
import ConfirmationModal from '@/components/ui/ConfirmationModal'
import UserStatusBadge from '@/components/ui/UserStatusBadge'
import { showToast } from '@/lib/toastApi'
import {
  deleteUserApi,
  getUserByIdApi,
  reinviteUserApi,
  updateUserApi,
  type ApiUser,
} from '@/lib/api/users'

const STATUS_OPTIONS = [
  { value: 'active', label: 'Active' },
  { value: 'inactive', label: 'Inactive' },
  { value: 'pending', label: 'Pending' },
  { value: 'expired', label: 'Expired' },
]

const inputClass =
  'w-full px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm text-slate-800 focus:ring-2 focus:ring-brand-teal/20 focus:border-brand-teal outline-none'

function formatDate(value?: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleDateString()
}

function fullName(user: ApiUser): string {
  return `${user.first_name ?? ''} ${user.last_name ?? ''}`.trim() || user.email
}

function canReinvite(user: ApiUser): boolean {
  const status = user.status ?? ''
  return !user.is_active && ['pending', 'reinvited', 'expired'].includes(status)
}

export default function UserDetail() {
  const { userId } = useParams<{ userId: string }>()
  const navigate = useNavigate()
  const [user, setUser] = useState<ApiUser | null>(null)
  const [loadedUserId, setLoadedUserId] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(false)
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [phone, setPhone] = useState('')
  const [status, setStatus] = useState('active')
  const [saving, setSaving] = useState(false)
  const [reinviting, setReinviting] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)

  const loading = !!userId && loadedUserId !== userId

  const loadUser = useCallback(() => {
    if (!userId) return
    getUserByIdApi(userId)
      .then((data) => {
        setUser(data)
        setError('')
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : 'Failed to load user.')
      })
      .finally(() => {
        setLoadedUserId(userId)
      })
  }, [userId])

  useEffect(() => {
    loadUser()
  }, [loadUser, reloadKey])

  const startEdit = () => {
    if (!user) return
    setFirstName(user.first_name ?? '')
    setLastName(user.last_name ?? '')
    setPhone(user.phone_number ?? '')
    setStatus(user.status ?? (user.is_active ? 'active' : 'inactive'))
    setEditing(true)
  }

  const handleSave = async (e: FormEvent) => {
    e.preventDefault()
    if (!user) return
    setSaving(true)
    try {
      const currentStatus = user.status ?? (user.is_active ? 'active' : 'inactive')
      const updated = await updateUserApi(user.id, {
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        phone_number: phone.trim(),
        ...(status !== currentStatus ? { status } : {}),
      })
      setUser(updated)
      setEditing(false)
      showToast('User updated.', 'success')
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to update user.', 'error')
    } finally {
      setSaving(false)
    }
  }

  const handleReinvite = async () => {
    if (!user) return
    setReinviting(true)
    try {
      await reinviteUserApi(user.id)
      showToast('Invitation email accepted for delivery.', 'success')
      setReloadKey((k) => k + 1)
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to re-invite user.', 'error')
    } finally {
      setReinviting(false)
    }
  }

  const handleDelete = async () => {
    if (!user) return
    setDeleting(true)
    try {
      await deleteUserApi(user.id)
      showToast('User deleted.', 'success')
      navigate('/super-admin/users')
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to delete user.', 'error')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="w-full max-w-4xl mx-auto animate-fade-in space-y-6">
      <Link
        to="/super-admin/users"
        className="inline-flex items-center gap-2 text-sm font-medium text-slate-600 hover:text-brand-teal"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to users
      </Link>

      {loading ? (
        <p className="py-10 text-center text-sm text-slate-500">Loading user...</p>
      ) : error || !user ? (
        <p className="py-10 text-center text-sm text-red-600">{error || 'User not found.'}</p>
      ) : (
        <>
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div>
              <h1 className="text-xl font-bold text-slate-800 tracking-tight">{fullName(user)}</h1>
              <p className="text-sm text-slate-500 mt-0.5">{user.email}</p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <UserStatusBadge
                status={user.status ?? (user.is_active ? 'active' : 'inactive')}
              />
              {canReinvite(user) && (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={handleReinvite}
                  loading={reinviting}
                  leftIcon={<Mail className="h-4 w-4" />}
                >
                  Reinvite
                </Button>
              )}
              <Button
                variant="secondary"
                size="sm"
                onClick={startEdit}
                leftIcon={<Pencil className="h-4 w-4" />}
              >
                Edit
              </Button>
              <Button
                variant="danger"
                size="sm"
                onClick={() => setDeleteOpen(true)}
                leftIcon={<Trash2 className="h-4 w-4" />}
              >
                Delete
              </Button>
            </div>
          </div>

          {editing && (
            <PageCard>
              <h2 className="text-base font-semibold text-slate-800 mb-4">Edit User</h2>
              <form onSubmit={handleSave} className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label htmlFor="detail-first-name" className="block text-sm font-medium text-slate-700 mb-1">
                      First Name
                    </label>
                    <input
                      id="detail-first-name"
                      type="text"
                      value={firstName}
                      onChange={(e) => setFirstName(e.target.value)}
                      className={inputClass}
                    />
                  </div>
                  <div>
                    <label htmlFor="detail-last-name" className="block text-sm font-medium text-slate-700 mb-1">
                      Last Name
                    </label>
                    <input
                      id="detail-last-name"
                      type="text"
                      value={lastName}
                      onChange={(e) => setLastName(e.target.value)}
                      className={inputClass}
                    />
                  </div>
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label htmlFor="detail-phone" className="block text-sm font-medium text-slate-700 mb-1">
                      Phone Number
                    </label>
                    <input
                      id="detail-phone"
                      type="text"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value)}
                      className={inputClass}
                    />
                  </div>
                  <div>
                    <label htmlFor="detail-status" className="block text-sm font-medium text-slate-700 mb-1">
                      Status
                    </label>
                    <select
                      id="detail-status"
                      value={status}
                      onChange={(e) => setStatus(e.target.value)}
                      className={inputClass}
                    >
                      {STATUS_OPTIONS.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
                <div className="flex justify-end gap-3 pt-1">
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => setEditing(false)}
                    disabled={saving}
                  >
                    Cancel
                  </Button>
                  <Button type="submit" loading={saving} loadingText="Saving...">
                    Save Changes
                  </Button>
                </div>
              </form>
            </PageCard>
          )}

          <PageCard>
            <dl className="grid gap-4 sm:grid-cols-2 text-sm">
              <div>
                <dt className="text-xs font-semibold uppercase text-slate-400">Email</dt>
                <dd className="mt-1 text-slate-700 break-all">{user.email}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase text-slate-400">Phone</dt>
                <dd className="mt-1 text-slate-700">{user.phone_number || '—'}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase text-slate-400">Joined</dt>
                <dd className="mt-1 text-slate-700">{formatDate(user.date_joined)}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase text-slate-400">Platform Super Admin</dt>
                <dd className="mt-1 text-slate-700">{user.is_superuser ? 'Yes' : 'No'}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase text-slate-400">Roles</dt>
                <dd className="mt-1 flex flex-wrap gap-1">
                  {(user.roles ?? []).map((role) => (
                    <span
                      key={role}
                      className="px-2 py-0.5 rounded-full bg-slate-100 text-xs font-semibold text-slate-600"
                    >
                      {role}
                    </span>
                  ))}
                  {(user.roles ?? []).length === 0 && <span className="text-slate-500">—</span>}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase text-slate-400">Last Invited</dt>
                <dd className="mt-1 text-slate-700">
                  {formatDate(user.last_invited_at)}
                  {user.reinvite_count ? ` (${user.reinvite_count} reinvites)` : ''}
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-xs font-semibold uppercase text-slate-400">Organizations</dt>
                <dd className="mt-1 space-y-1 text-slate-700">
                  {(user.organizations ?? []).map((org) => (
                    <div key={org.org_id}>
                      {org.name}
                      {org.role ? ` — ${org.role}` : ''}
                    </div>
                  ))}
                  {(user.organizations ?? []).length === 0 && <span className="text-slate-500">—</span>}
                </dd>
              </div>
            </dl>
          </PageCard>
        </>
      )}

      <ConfirmationModal
        isOpen={deleteOpen}
        onClose={() => setDeleteOpen(false)}
        onConfirm={handleDelete}
        title="Delete user"
        message={
          user
            ? `Delete ${user.email}? They will lose access immediately and be removed from all organizations.`
            : ''
        }
        confirmText="Delete User"
        isLoading={deleting}
      />
    </div>
  )
}
