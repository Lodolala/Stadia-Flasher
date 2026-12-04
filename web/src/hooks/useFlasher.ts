import { useCallback, useEffect, useRef, useState } from 'react'

export type DeviceState =
  | 'none'
  | 'normal'
  | 'stadia_boot'
  | 'sdp_unfused'
  | 'sdp_fused'
  | 'sdp_unknown'
  | 'flashloader'
  | 'xbox'
  | 'xbox_bt'

export type Device = { vid: string; pid: string; product: string; serial: string }
export type Probe = { state: DeviceState; label: string; backend: string; devices: Device[] }

export type Phase =
  | 'idle'
  | 'sdp'
  | 'firmware'
  | 'flashing'
  | 'done'
  | 'error'
  | 'backup'
  | 'confirm_image'

export type BackupProgress = { done: number; total: number; rate_kb: number; eta_s: number }

export type FlashResult = {
  state?: Probe
  firmware?: string
  becomes?: string
  image?: string
  partition?: string
}

export type ImageInfo = {
  path: string
  name: string
  size: number
  sha256: string
  bootable: boolean
  slot: number
  partition: string
  reset_handler: string
}

const SDP_STATES: DeviceState[] = ['sdp_unfused', 'sdp_fused', 'sdp_unknown', 'flashloader']

function wsUrl() {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${location.host}/ws`
}

export function useFlasher() {
  const [probe, setProbe] = useState<Probe | null>(null)
  const [connected, setConnected] = useState(false)
  const [started, setStarted] = useState(false)
  const [flashing, setFlashing] = useState(false)
  const [finished, setFinished] = useState(false)
  const [progress, setProgress] = useState(0)
  const [logs, setLogs] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)
  const [backupProgress, setBackupProgress] = useState<BackupProgress | null>(null)
  const [backingUp, setBackingUp] = useState(false)
  const [lastBackup, setLastBackup] = useState<{ path: string; sha256: string } | null>(null)
  const [pendingImage, setPendingImage] = useState<ImageInfo | null>(null)
  const [doneInfo, setDoneInfo] = useState<FlashResult | null>(null)
  const [driverState, setDriverState] = useState<'unknown' | 'ok' | 'missing' | 'launched'>(
    'unknown',
  )
  const [driverNote, setDriverNote] = useState('')
  const [driverSteps, setDriverSteps] = useState<string[]>([])
  const wsRef = useRef<WebSocket | null>(null)

  const pushLog = useCallback((s: string) => {
    setLogs((prev) => (prev.length > 400 ? [...prev.slice(-400), s] : [...prev, s]))
  }, [])

  useEffect(() => {
    let closed = false
    let retry: ReturnType<typeof setTimeout>

    const connect = () => {
      if (closed) return
      const ws = new WebSocket(wsUrl())
      wsRef.current = ws

      ws.onopen = () => {
        setConnected(true)
        pushLog('已连接本地刷写服务')
      }
      ws.onclose = () => {
        setConnected(false)
        if (!closed) retry = setTimeout(connect, 1200)
      }
      ws.onerror = () => ws.close()
      ws.onmessage = (ev) => {
        let msg: { type: string; data: unknown }
        try {
          msg = JSON.parse(ev.data)
        } catch {
          return
        }
        switch (msg.type) {
          case 'state':
            setProbe(msg.data as Probe)
            break
          case 'log':
            pushLog(String(msg.data))
            break
          case 'progress':
            setProgress(Number(msg.data))
            break
          case 'done':
            setFlashing(false)
            setFinished(true)
            setProgress(100)
            setDoneInfo(msg.data as FlashResult)
            break
          case 'error':
            setFlashing(false)
            setBackingUp(false)
            setBackupProgress(null)
            setError(String(msg.data))
            pushLog(`[错误] ${msg.data}`)
            break
          case 'driver': {
            const d = msg.data as { ok: boolean; note: string; steps: string[] }
            setDriverNote(d.note)
            setDriverSteps(d.steps ?? [])
            setDriverState(d.ok ? 'launched' : 'missing')
            pushLog(d.note)
            break
          }
          case 'driver_ok':
            if (msg.data === true) {
              setDriverState('ok')
              pushLog('驱动已就绪，设备可以访问')
            } else if (msg.data === false) {
              setDriverState('missing')
              pushLog('设备打不开：需要先装 WinUSB 驱动（点下面的「一键装驱动」）')
            } else {
              pushLog('当前不在 SDP，跳过驱动检查')
            }
            break
          case 'backup_progress':
            setBackupProgress(msg.data as BackupProgress)
            break
          case 'backup_done': {
            const r = msg.data as { path: string; sha256: string }
            setBackingUp(false)
            setBackupProgress(null)
            setLastBackup({ path: r.path, sha256: r.sha256 })
            break
          }
          case 'backup_cancelled':
            setBackingUp(false)
            setBackupProgress(null)
            pushLog('备份已取消，未完成的文件已删除')
            break
          case 'image':
            setPendingImage(msg.data as ImageInfo)
            break
        }
      }
    }

    connect()
    return () => {
      closed = true
      clearTimeout(retry)
      wsRef.current?.close()
    }
  }, [pushLog])

  const send = useCallback(
    (payload: Record<string, unknown>) => {
      const ws = wsRef.current
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify(payload))
      } else {
        pushLog('[本地服务未连接，操作未发送] 请等右上角状态恢复后再试')
      }
    },
    [pushLog],
  )

  const start = useCallback(() => {
    setStarted(true)
    setError(null)
    setFinished(false)
    setLogs([])
    send({ cmd: 'check_driver' })
    send({ cmd: 'info' })
  }, [send])

  const flash = useCallback(
    (firmware: number) => {
      setFlashing(true)
      setFinished(false)
      setError(null)
      setProgress(0)
      setDoneInfo(null)
      send({ cmd: 'flash', firmware })
    },
    [send],
  )

  const installDriver = useCallback(() => send({ cmd: 'open_zadig' }), [send])
  const recheckDriver = useCallback(() => send({ cmd: 'check_driver' }), [send])

  const startBackup = useCallback(
    (partition: 'a' | 'b') => {
      setError(null)
      setLastBackup(null)
      setBackingUp(true)
      setBackupProgress({ done: 0, total: 0, rate_kb: 0, eta_s: 0 })
      pushLog(partition === 'b' ? '开始备份 App B（原厂固件）…' : '开始备份 App A…')
      send({ cmd: 'backup', partition })
    },
    [send, pushLog],
  )

  const uploadImage = useCallback(
    async (file: File) => {
      setError(null)
      pushLog(`读取本地镜像：${file.name}（${Math.max(1, Math.round(file.size / 1024))} KB）`)
      try {
        const res = await fetch(`/api/upload?name=${encodeURIComponent(file.name)}`, {
          method: 'POST',
          body: file,
        })
        if (!res.ok) {
          const detail = (await res.json().catch(() => ({}))) as { detail?: string }
          throw new Error(detail.detail ?? `HTTP ${res.status}`)
        }
        const info = (await res.json()) as ImageInfo
        setPendingImage(info)
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err)
        setError(`镜像解析失败：${msg}`)
        pushLog(`[错误] ${msg}`)
      }
    },
    [pushLog],
  )

  const openFolder = useCallback((path: string) => {
    void fetch('/api/open-folder', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    }).catch(() => undefined)
  }, [])

  const flashImage = useCallback(
    (path: string) => {
      setPendingImage(null)
      setFlashing(true)
      setFinished(false)
      setError(null)
      setProgress(0)
      setDoneInfo(null)
      send({ cmd: 'flash_file', path })
    },
    [send],
  )

  const cancelTask = useCallback(() => {
    send({ cmd: 'cancel' })
  }, [send])

  const dismissImage = useCallback(() => setPendingImage(null), [])

  const reset = useCallback(() => {
    setStarted(false)
    setFlashing(false)
    setFinished(false)
    setProgress(0)
    setLogs([])
    setError(null)
    setBackingUp(false)
    setBackupProgress(null)
    setLastBackup(null)
    setPendingImage(null)
    setDoneInfo(null)
  }, [])

  let phase: Phase = 'idle'
  if (finished) phase = 'done'
  else if (error) phase = 'error'
  else if (flashing) phase = 'flashing'
  else if (backingUp) phase = 'backup'
  else if (pendingImage) phase = 'confirm_image'
  else if (started) phase = SDP_STATES.includes(probe?.state ?? 'none') ? 'firmware' : 'sdp'

  return {
    probe,
    connected,
    phase,
    progress,
    logs,
    error,
    backupProgress,
    lastBackup,
    pendingImage,
    doneInfo,
    start,
    flash,
    startBackup,
    uploadImage,
    openFolder,
    flashImage,
    dismissImage,
    cancelTask,
    installDriver,
    recheckDriver,
    driverState,
    driverNote,
    driverSteps,
    reset,
  }
}
