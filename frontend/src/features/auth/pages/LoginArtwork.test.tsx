// SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen } from '@testing-library/react'
import LoginArtwork from './LoginArtwork'

const OriginalIntersectionObserver = globalThis.IntersectionObserver

afterEach(() => {
  cleanup()
  globalThis.IntersectionObserver = OriginalIntersectionObserver
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

function setupVisibleArtwork(desktop: boolean, reducedMotion: boolean) {
  vi.spyOn(window, 'matchMedia').mockImplementation(query => ({
    matches: query.includes('min-width') ? desktop : reducedMotion,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }))
  const intersectionDisconnect = vi.fn()
  const resizeDisconnect = vi.fn()
  // The shared test setup defines this global writable but non-configurable.
  globalThis.IntersectionObserver = class {
    constructor(callback: IntersectionObserverCallback) {
      this.observe = () => callback(
        [{ isIntersecting: true } as IntersectionObserverEntry],
        this as unknown as IntersectionObserver,
      )
    }
    observe: () => void
    disconnect = intersectionDisconnect
  } as unknown as typeof IntersectionObserver
  vi.stubGlobal('ResizeObserver', class {
    constructor(callback: ResizeObserverCallback) {
      this.observe = () => callback([], this as unknown as ResizeObserver)
    }
    observe: () => void
    disconnect = resizeDisconnect
  })
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
  vi.spyOn(HTMLCanvasElement.prototype, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 720, 560))
  const getContext = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => null)
  let time = 0
  let nextId = 0
  let pending: { id: number; callback: FrameRequestCallback } | undefined
  vi.spyOn(performance, 'now').mockImplementation(() => time)
  const requestFrame = vi.spyOn(window, 'requestAnimationFrame').mockImplementation(callback => {
    const id = ++nextId
    pending = { id, callback }
    return id
  })
  const cancelFrame = vi.spyOn(window, 'cancelAnimationFrame').mockImplementation(id => {
    if (pending?.id === id) pending = undefined
  })

  function advanceTo(timestamp: number) {
    const delta = timestamp - time
    time = timestamp
    act(() => {
      if (vi.isFakeTimers()) vi.advanceTimersByTime(delta)
      const frame = pending
      pending = undefined
      frame?.callback(timestamp)
    })
  }

  return {
    getContext, requestFrame, cancelFrame, intersectionDisconnect, resizeDisconnect,
    advanceTo,
    hasPendingFrame: () => pending !== undefined,
    nextFrame: (timestamp = 16) => {
      if (!pending) throw new Error('No requested frame')
      advanceTo(timestamp)
    },
    setHidden: (value: boolean) => {
      hidden.mockReturnValue(value)
      act(() => document.dispatchEvent(new Event('visibilitychange')))
    },
  }
}

function enableFakeWebGL(harness: ReturnType<typeof setupVisibleArtwork>) {
  const phaseLocation = {}
  const gl = {
    VERTEX_SHADER: 0x8b31, FRAGMENT_SHADER: 0x8b30, COMPILE_STATUS: 0x8b81,
    LINK_STATUS: 0x8b82, ARRAY_BUFFER: 0x8892, STATIC_DRAW: 0x88e4,
    FLOAT: 0x1406, TRIANGLES: 4,
    createShader: vi.fn(() => ({})), shaderSource: vi.fn(), compileShader: vi.fn(),
    getShaderParameter: vi.fn(() => true), deleteShader: vi.fn(),
    createProgram: vi.fn(() => ({})), attachShader: vi.fn(), linkProgram: vi.fn(),
    getProgramParameter: vi.fn(() => true), deleteProgram: vi.fn(),
    createBuffer: vi.fn(() => ({})), deleteBuffer: vi.fn(),
    getAttribLocation: vi.fn(() => 0),
    getUniformLocation: vi.fn((_program, name: string) => name === 'u_phase' ? phaseLocation : {}),
    useProgram: vi.fn(), bindBuffer: vi.fn(), bufferData: vi.fn(),
    enableVertexAttribArray: vi.fn(), vertexAttribPointer: vi.fn(),
    viewport: vi.fn(), uniform1f: vi.fn(), uniform2f: vi.fn(), drawArrays: vi.fn(),
  }
  harness.getContext.mockReturnValue(gl as unknown as WebGLRenderingContext)
  // Only inspect the phase uniform; the other uniforms express viewport sizing.
  return {
    gl,
    phase: () => gl.uniform1f.mock.calls.filter(([location]) => location === phaseLocation).at(-1)?.[1],
  }
}

describe('LoginArtwork', () => {
  it.each([
    [false, false],
    [true, true],
  ])('does not animate when desktop=%s and reduced motion=%s', (desktop, reducedMotion) => {
    const harness = setupVisibleArtwork(desktop, reducedMotion)
    const { container, unmount } = render(<LoginArtwork />)
    expect(container.querySelector('canvas')).toHaveAttribute('aria-hidden', 'true')
    expect(container.querySelector('button')).not.toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
    expect(harness.requestFrame).not.toHaveBeenCalled()
    expect(harness.getContext).not.toHaveBeenCalled()
    unmount()
    expect(harness.intersectionDisconnect).toHaveBeenCalledOnce()
    expect(harness.resizeDisconnect).toHaveBeenCalledOnce()
  })

  it('leaves the static artwork in place if WebGL is unavailable', () => {
    const harness = setupVisibleArtwork(true, false)
    const { container } = render(<LoginArtwork />)
    expect(harness.requestFrame).toHaveBeenCalledOnce()
    harness.nextFrame()
    expect(harness.getContext).toHaveBeenCalledOnce()
    expect(harness.requestFrame).toHaveBeenCalledOnce()
    expect(container.querySelector('canvas')).not.toHaveAttribute('data-ready')
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('plays just one short intro, then remains still without a pause or play control', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const harness = setupVisibleArtwork(true, false)
    const { gl, phase } = enableFakeWebGL(harness)
    const { container } = render(<LoginArtwork />)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
    harness.nextFrame(16)
    const firstPhase = phase()
    harness.nextFrame(1000)
    expect(phase()).not.toBe(firstPhase)
    expect(container.querySelector('canvas')).toHaveAttribute('data-ready', 'true')
    expect(screen.queryByRole('button')).not.toBeInTheDocument()

    harness.nextFrame(4100)
    expect(phase()).toBeCloseTo(Math.PI * 2)
    expect(harness.hasPendingFrame()).toBe(false)
    expect(container.querySelector('button')).not.toBeInTheDocument()
    const finalDraws = gl.drawArrays.mock.calls.length
    const finalPhase = phase()
    harness.advanceTo(12000)
    expect(gl.drawArrays).toHaveBeenCalledTimes(finalDraws)
    expect(phase()).toBe(finalPhase)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('hard-stops pending animation before five seconds even if rendering stalls', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const harness = setupVisibleArtwork(true, false)
    const { gl, phase } = enableFakeWebGL(harness)
    render(<LoginArtwork />)
    harness.nextFrame(16)
    const lastPhase = phase()
    const lastDraws = gl.drawArrays.mock.calls.length
    harness.advanceTo(4700)
    expect(harness.hasPendingFrame()).toBe(false)
    expect(gl.drawArrays).toHaveBeenCalledTimes(lastDraws)
    expect(phase()).toBe(lastPhase)
  })

  it('permanently stops moving when the tab becomes hidden, without resuming on return', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const harness = setupVisibleArtwork(true, false)
    const { phase } = enableFakeWebGL(harness)
    render(<LoginArtwork />)
    harness.nextFrame(16)
    harness.nextFrame(1000)
    const frozenPhase = phase()
    harness.setHidden(true)
    expect(harness.hasPendingFrame()).toBe(false)
    harness.setHidden(false)
    harness.advanceTo(1500)
    expect(harness.hasPendingFrame()).toBe(false)
    expect(phase()).toBe(frozenPhase)
    harness.advanceTo(3500)
    expect(phase()).toBe(frozenPhase)
  })

  it('cancels a pending animation frame when the artwork unmounts', () => {
    const harness = setupVisibleArtwork(true, false)
    const { unmount } = render(<LoginArtwork />)
    expect(harness.requestFrame).toHaveBeenCalledOnce()
    unmount()
    expect(harness.cancelFrame).toHaveBeenCalledWith(1)
    expect(harness.getContext).not.toHaveBeenCalled()
  })
})
