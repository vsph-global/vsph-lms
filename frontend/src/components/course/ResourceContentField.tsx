// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import Dropdown from '@/components/ui/Dropdown'

/** Content types a learning resource can hold. Mirrors the API `content_type` values. */
export type ResourceContentType = 'link' | 'pdf' | 'video'

const RESOURCE_TYPE_OPTIONS: ReadonlyArray<{ value: ResourceContentType; label: string }> = [
  { value: 'link', label: 'Link' },
  { value: 'pdf', label: 'PDF' },
  { value: 'video', label: 'Video' },
]

const URL_INPUT_CLASS =
  'w-full px-4 py-2 rounded-xl border border-slate-200 focus:ring-2 focus:ring-brand-teal/20 focus:border-brand-teal outline-none'

const FILE_INPUT_CLASS =
  'w-full px-4 py-2 rounded-xl border border-slate-200 focus:ring-2 focus:ring-brand-teal/20 focus:border-brand-teal outline-none bg-slate-50'

type ResourceContentFieldProps = Readonly<{
  /** Unique prefix so multiple instances don't collide on element ids. */
  idPrefix: string
  type: ResourceContentType
  onTypeChange: (type: ResourceContentType) => void
  url: string
  onUrlChange: (url: string) => void
  /** Currently selected file (for display/clear). Optional for flows that only use URLs. */
  file?: File | null
  /** Called when a file is selected or cleared. Optional for flows that only use URLs. */
  onFileChange?: (file: File | null) => void
  /** Require a URL or file to be provided (add flow). Edit keeps the existing value. */
  required?: boolean
  className?: string
}>

const HAS_FILE_TYPES: ReadonlyArray<ResourceContentType> = ['video', 'pdf']

/**
 * Reusable "resource content" field: a type dropdown plus a URL input or file
 * upload. For video and PDF types, a local file can be selected for direct
 * upload to S3 (handled by the caller). Shared by the add and edit resource
 * flows.
 */
export default function ResourceContentField({
  idPrefix,
  type,
  onTypeChange,
  url,
  onUrlChange,
  file,
  onFileChange,
  required = false,
  className = '',
}: ResourceContentFieldProps) {
  const urlFieldId = `${idPrefix}-url`
  const fileFieldId = `${idPrefix}-file`
  const acceptsFile = HAS_FILE_TYPES.includes(type)
  const hasFileUpload = acceptsFile && !!onFileChange

  return (
    <div className={`grid grid-cols-1 sm:grid-cols-3 gap-3 ${className}`}>
      <div className="sm:col-span-1">
        <p className="block text-sm font-medium text-slate-700 mb-1">Type</p>
        <Dropdown<ResourceContentType>
          label=""
          value={type}
          options={[...RESOURCE_TYPE_OPTIONS]}
          onChange={onTypeChange}
        />
      </div>
      <div className="sm:col-span-2">
        {hasFileUpload ? (
          <>
            <label
              htmlFor={fileFieldId}
              className="block text-sm font-medium text-slate-700 mb-1"
            >
              Upload file
            </label>
            <input
              id={fileFieldId}
              type="file"
              className={FILE_INPUT_CLASS}
              accept={type === 'video' ? 'video/*' : 'application/pdf'}
              onChange={(e) => {
                const f = e.target.files?.[0] ?? null
                onFileChange(f)
              }}
            />
            {file && (
              <p className="mt-1 text-xs text-slate-500">
                {file.name} ({Math.round(file.size / 1024)} KB)
              </p>
            )}
            <div className="mt-2">
              <label htmlFor={urlFieldId} className="block text-xs font-medium text-slate-500 mb-1">
                Or URL (YouTube link, direct MP4/PDF URL, etc.)
              </label>
              <input
                id={urlFieldId}
                value={url}
                onChange={(e) => onUrlChange(e.target.value)}
                className={URL_INPUT_CLASS}
                placeholder="https://..."
              />
            </div>
          </>
        ) : (
          <>
            <label htmlFor={urlFieldId} className="block text-sm font-medium text-slate-700 mb-1">
              URL
            </label>
            <input
              id={urlFieldId}
              value={url}
              onChange={(e) => onUrlChange(e.target.value)}
              className={URL_INPUT_CLASS}
              placeholder="https://..."
              required={required}
            />
          </>
        )}
      </div>
    </div>
  )
}
