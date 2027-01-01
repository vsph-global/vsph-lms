// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Plus, Search, Upload, Users as UsersIcon } from 'lucide-react'
import PageCard from '@/components/ui/PageCard'
import Button from '@/components/ui/Button'
import ConfirmationModal from '@/components/ui/ConfirmationModal'
import UserStatusBadge from '@/components/ui/UserStatusBadge'
import { showToast } from '@/lib/toastApi'
import { deleteUserApi, getUsersPaginatedApi, type ApiUser } from '@/lib/api/users'
import { getOrganizationsApi, type ApiOrganization } from '@/lib/api/organizations'
import UserFormModal from './UserFormModal'
import BulkUploadUsersModal from './BulkUploadUsersModal'

const PAGE_SIZE = 20
const ROLE_FILTERS = [
  { value: '', label: 'All roles' },
  { value: 'org_admin', label: 'Organization Admin' },
  { value: 'teacher', label: 'Teacher' },
  { value: 'student', label: 'Student' },
  { value: 'superadmin', label: 'Super Admin' },
]

function formatDate(value?: string): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleDateString()
}

function fullName(user: ApiUser): string {
  return `${user.first_name ?? ''} ${user.last_name ?? ''}`.trim() || '—'
}

export default function Users() {
  const navigate = useNavigate()
  const [rows, setRows] = useState<ApiUser[]>([])
  const [count, setCount] = useState(0)
  const [page, setPage] = useState(1)
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [orgFilter, setOrgFilter] = useState('')
  const [orgs, setOrgs] = useState<ApiOrganization[]>([])
  const [loadedKey, setLoadedKey] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [reloadKey, setReloadKey] = useState(0)
  const [formOpen, setFormOpen] = useState(false)
  const [bulkOpen, setBulkOpen] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<ApiUser | null>(null)
  const [deleting, setDeleting] = useState(false)

  useEffect(() => {
    let active = true
    getOrganizationsApi()
      .then((list) => {
        if (active) setOrgs(list)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  const requestKey = `${page}|${search}|${roleFilter}|${orgFilter}|${reloadKey}`
  const loading = loadedKey !== requestKey

  const loadUsers = useCallback(() => {
    getUsersPaginatedApi(
      {
        search: search || undefined,
        role: roleFilter || undefined,
        organization: orgFilter || undefined,
      },
      page,
    )
      .then((data) => {
        setRows(data.results)
        setCount(data.count)
        setError('')
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : 'Failed to load users.')
      })
      .finally(() => {
        setLoadedKey(requestKey)
      })
  }, [page, search, roleFilter, orgFilter, requestKey])

  useEffect(() => {
    loadUsers()
  }, [loadUsers])

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault()
    setPage(1)
    setSearch(searchInput.trim())
  }

  const handleRoleFilter = (value: string) => {
    setPage(1)
    setRoleFilter(value)
  }

  const handleOrgFilter = (value: string) => {
    setPage(1)
    setOrgFilter(value)
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await deleteUserApi(deleteTarget.id)
      showToast('User deleted.', 'success')
      setDeleteTarget(null)
      if (rows.length === 1 && page > 1) setPage((p) => p - 1)
      else setReloadKey((k) => k + 1)
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Failed to delete user.', 'error')
    } finally {
      setDeleting(false)
    }
  }

  const handleSaved = (user: ApiUser) => {
    showToast(!user.is_active && ['pending', 'reinvited'].includes(user.status ?? '')
      ? 'User created. Invitation email accepted for delivery.'
      : 'User created.', 'success')
    setFormOpen(false)
    setReloadKey((k) => k + 1)
  }

  const handleBulkUploaded = () => {
    setBulkOpen(false)
    setReloadKey((k) => k + 1)
  }

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE))

  return (
    <div className="w-full max-w-6xl xl:max-w-7xl mx-auto animate-fade-in space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-800 tracking-tight flex items-center gap-2">
            <UsersIcon className="h-6 w-6 text-brand-teal" />
            Users
          </h1>
          <p className="text-slate-600 mt-1">Every user on the platform.</p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            onClick={() => setBulkOpen(true)}
            leftIcon={<Upload className="h-4 w-4" />}
          >
            Bulk Upload
          </Button>
          <Button onClick={() => setFormOpen(true)} leftIcon={<Plus className="h-4 w-4" />}>
            New User
          </Button>
        </div>
      </div>

      <form onSubmit={handleSearch} className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400" />
          <label htmlFor="user-search" className="sr-only">
            Search users
          </label>
          <input
            id="user-search"
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search by name or email..."
            className="w-full pl-9 pr-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm focus:ring-2 focus:ring-brand-teal/20 focus:border-brand-teal outline-none"
          />
        </div>
        <label htmlFor="user-role-filter" className="sr-only">
          Filter by role
        </label>
        <select
          id="user-role-filter"
          value={roleFilter}
          onChange={(e) => handleRoleFilter(e.target.value)}
          className="px-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm text-slate-700"
        >
          {ROLE_FILTERS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <label htmlFor="user-org-filter" className="sr-only">
          Filter by organization
        </label>
        <select
          id="user-org-filter"
          value={orgFilter}
          onChange={(e) => handleOrgFilter(e.target.value)}
          className="px-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm text-slate-700"
        >
          <option value="">All organizations</option>
          {orgs.map((org) => (
            <option key={org.id} value={org.id}>
              {org.name}
            </option>
          ))}
        </select>
        <button
          type="submit"
          className="px-4 py-2.5 rounded-xl bg-brand-teal text-white text-sm font-semibold hover:opacity-90"
        >
          Search
        </button>
      </form>

      <PageCard>
        {loading ? (
          <p className="py-12 text-center text-slate-500 text-sm">Loading users...</p>
        ) : error ? (
          <div className="py-8 text-center">
            <p className="text-sm text-red-600">{error}</p>
            <button
              type="button"
              onClick={() => setReloadKey((k) => k + 1)}
              className="mt-3 px-4 py-2 rounded-xl border border-slate-200 bg-white text-sm font-semibold text-slate-700 hover:border-brand-teal/40"
            >
              Retry
            </button>
          </div>
        ) : rows.length === 0 ? (
          <p className="py-10 text-center text-slate-500 text-sm">No users found.</p>
        ) : (
          <>
            <div className="overflow-x-auto rounded-xl border border-slate-200/80">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50/80 text-left text-xs font-semibold uppercase text-slate-500">
                    <th className="py-3 px-4">Name</th>
                    <th className="py-3 px-4">Email</th>
                    <th className="py-3 px-4">Roles</th>
                    <th className="py-3 px-4">Organizations</th>
                    <th className="py-3 px-4 text-center">Status</th>
                    <th className="py-3 px-4">Joined</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((user) => (
                    <tr key={user.id} className="border-b border-slate-100 last:border-0">
                      <td className="py-3 px-4">
                        <Link
                          to={`/super-admin/users/${user.id}`}
                          className="font-semibold text-brand-teal hover:underline"
                        >
                          {fullName(user)}
                        </Link>
                      </td>
                      <td className="py-3 px-4 text-slate-600">{user.email}</td>
                      <td className="py-3 px-4">
                        <div className="flex flex-wrap gap-1">
                          {(user.roles ?? []).map((role) => (
                            <span
                              key={role}
                              className="px-2 py-0.5 rounded-full bg-slate-100 text-xs font-semibold text-slate-600"
                            >
                              {role}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-slate-600">
                        {(user.organizations ?? []).map((org) => org.name).join(', ') || '—'}
                      </td>
                      <td className="py-3 px-4 text-center">
                        <UserStatusBadge
                          status={user.status ?? (user.is_active ? 'active' : 'inactive')}
                        />
                      </td>
                      <td className="py-3 px-4 text-slate-500 whitespace-nowrap">
                        {formatDate(user.date_joined)}
                      </td>
                      <td className="py-3 px-4">
                        <div className="flex items-center justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => navigate(`/super-admin/users/${user.id}`)}
                            className="px-2.5 py-1 rounded-lg text-xs font-semibold text-slate-600 hover:bg-slate-100"
                          >
                            View
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeleteTarget(user)}
                            className="px-2.5 py-1 rounded-lg text-xs font-semibold text-red-600 hover:bg-red-50"
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex items-center justify-between pt-4 text-sm text-slate-500">
              <span>
                {count} {count === 1 ? 'user' : 'users'} — Page {page} of {totalPages}
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  disabled={page <= 1}
                  className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white font-medium hover:border-brand-teal/40 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  Previous
                </button>
                <button
                  type="button"
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  disabled={page >= totalPages}
                  className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white font-medium hover:border-brand-teal/40 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  Next
                </button>
              </div>
            </div>
          </>
        )}
      </PageCard>

      {formOpen && (
        <UserFormModal
          open
          onClose={() => setFormOpen(false)}
          onSaved={handleSaved}
        />
      )}

      {bulkOpen && (
        <BulkUploadUsersModal
          open
          onClose={() => setBulkOpen(false)}
          onUploaded={handleBulkUploaded}
        />
      )}

      <ConfirmationModal
        isOpen={!!deleteTarget}
        onClose={() => setDeleteTarget(null)}
        onConfirm={handleDelete}
        title="Delete user"
        message={
          deleteTarget
            ? `Delete ${deleteTarget.email}? They will lose access immediately and be removed from all organizations.`
            : ''
        }
        confirmText="Delete User"
        isLoading={deleting}
      />
    </div>
  )
}
