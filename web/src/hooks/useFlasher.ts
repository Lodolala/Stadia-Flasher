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
  | 'xbox_bt_paired'

export type Device = { vid: string; pid: string; product: string; serial: string }
export type Probe = { state: DeviceState; label: string; backend: string; devices: Device[] }
export type FuseStatus = {
  burned: boolean | null
  raw?: string
  state?: Probe
  note?: string
}

export type Phase =
  | 'idle'
  | 'sdp'
  | 'firmware'
  | 'flashing'
  | 'done'
  | 'error'
  | 'backup'
  | 'confirm_image'
  | 'driver_check'
  | 'driver_missing'
  | 'fuse_check'
  | 'fuse'
  | 'fuse_burning'

export type SerialInfo = { serial: string; blocked: boolean }

export type BtNameMode = 'stadia' | 'xbox' | 'fixed' | 'auto' | 'custom'
export type UsbNameMode = 'stock' | 'xbox' | 'custom'

export type UpdateInfo = { current: string; latest: string; url: string; newer: boolean }

export type SelfCheck = {
  ok: boolean
  state: string
  label: string
  ids: string[]
  expect: string
  id_match: boolean | null
  xinput: number
  audio: string[]
}


export type BackupProgress = { done: number; total: number; rate_kb: number; eta_s: number }

export const PREVIEW_PHASES: Phase[] = [
  'idle',
  'sdp',
  'driver_check',
  'driver_missing',
  'fuse_check',
  'fuse',
  'fuse_burning',
  'firmware',
  'flashing',
  'backup',
  'confirm_image',
  'done',
  'error',
]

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
  const [logFile, setLogFile] = useState('')
  const [backupProgress, setBackupProgress] = useState<BackupProgress | null>(null)
  const [backingUp, setBackingUp] = useState(false)
  const [lastBackup, setLastBackup] = useState<{ path: string; sha256: string } | null>(null)
  const [pendingImage, setPendingImage] = useState<ImageInfo | null>(null)
  const [doneInfo, setDoneInfo] = useState<FlashResult | null>(null)
  const [fuseRequired, setFuseRequired] = useState<string | null>(null)
  const [burningFuse, setBurningFuse] = useState(false)
  const [fuseChecking, setFuseChecking] = useState(false)
  const [fuseCheckDone, setFuseCheckDone] = useState(false)
  const fuseCheckDoneRef = useRef(false)
  const burningFuseRef = useRef(false)
  const [fuseSkipped, setFuseSkipped] = useState(false)
  const [driverState, setDriverState] = useState<'unknown' | 'ok' | 'missing' | 'launched'>(
    'unknown',
  )
  const [driverChecking, setDriverChecking] = useState(false)
  const [driverChecked, setDriverChecked] = useState(false)
  const [driverReady, setDriverReady] = useState(false)
  const [driverNote, setDriverNote] = useState('')
  const [driverSteps, setDriverSteps] = useState<string[]>([])
  const [driverInstalling, setDriverInstalling] = useState(false)
  const [driverInstallNote, setDriverInstallNote] = useState('')
  const [driverInstallLog, setDriverInstallLog] = useState<string[]>([])
  const [serialInfo, setSerialInfo] = useState<SerialInfo | null>(null)
  const [btNameMode, setBtNameMode] = useState<BtNameMode>('auto')
  const [usbNameMode, setUsbNameMode] = useState<UsbNameMode>('stock')
  const [btSuffix, setBtSuffix] = useState('')
  const [btCustom, setBtCustom] = useState('')
  const [usbCustom, setUsbCustom] = useState('')
  const [updateInfo, setUpdateInfo] = useState<UpdateInfo | null>(null)
  const [selfCheck, setSelfCheck] = useState<SelfCheck | null>(null)
  const wsRef = useRef<WebSocket | null>(null)
  const seenSdpStateRef = useRef<string | null>(null)
  const fuseBurnedRef = useRef(false)
  const checkedFuseRef = useRef(false)
  const checkedDriverRef = useRef(false)
  const driverReadyRef = useRef(false)
  const driverTimerRef = useRef<number | null>(null)
  const driverInFlightRef = useRef(false)

  const pushLog = useCallback((s: string) => {
    setLogs((prev) => (prev.length > 400 ? [...prev.slice(-400), s] : [...prev, s]))
  }, [])

  useEffect(() => {
    if (!driverChecking) return
    const timer = window.setTimeout(() => {
      driverInFlightRef.current = false
      setDriverChecking(false)
      pushLog('驱动检查等待超时，已退出转圈；可重试或手动确认已装 WinUSB')
    }, 15000)
    return () => window.clearTimeout(timer)
  }, [driverChecking, pushLog])

  useEffect(() => {
    if (!fuseChecking) return
    const timer = window.setTimeout(() => {
      setFuseChecking(false)
      fuseCheckDoneRef.current = true
      setFuseCheckDone(true)
    }, 1400)
    return () => window.clearTimeout(timer)
  }, [fuseChecking])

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
          case 'state': {
            const raw = msg.data as Probe
            const st: Probe =
              fuseBurnedRef.current && raw.state === 'sdp_unfused'
                ? {
                    ...raw,
                    state: 'sdp_fused' as Probe['state'],
                    label: '已进入 SDP（熔丝已烧，可直接 flashloader）',
                  }
                : raw
            setProbe(st)
            if (['sdp_fused', 'sdp_unfused', 'sdp_unknown'].includes(st.state)) {
              if (seenSdpStateRef.current === null) {
                // First time entering SDP in this session: run both checks.
                seenSdpStateRef.current = st.state
                checkedDriverRef.current = false
                checkedFuseRef.current = false
                setDriverChecking(false)
                setDriverChecked(false)
                setDriverReady(false)
                driverReadyRef.current = false
                setDriverState('unknown')
                fuseCheckDoneRef.current = false
                setFuseCheckDone(false)
                setFuseSkipped(false)
                // Do not start fuse check before the driver check finishes.
                setFuseChecking(false)
                setFuseRequired(null)
              } else if (seenSdpStateRef.current !== st.state) {
                // Product name can flicker inside SDP; do not restart checks.
                seenSdpStateRef.current = st.state
              }
              if (st.state === 'sdp_fused') {
                fuseBurnedRef.current = true
                fuseCheckDoneRef.current = true
                setFuseCheckDone(true)
                setFuseRequired(null)
                setFuseChecking(false)
              }
            }
            // Non-SDP states (including a brief "none" during USB
            // re-enumeration) intentionally do not reset the checks.
            // Use the explicit reset button for a new controller.
            break
          }
          case 'log_file':
            setLogFile(String(msg.data))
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
          case 'cancelled':
            setFlashing(false)
            setBackingUp(false)
            setBackupProgress(null)
            setError(null)
            pushLog(`[已取消] ${String(msg.data)}`)
            break
          case 'error': {
            const text = String(msg.data)
            setFlashing(false)
            setBackingUp(false)
            setBackupProgress(null)
            burningFuseRef.current = false
            setBurningFuse(false)
            if (/设备打不开|Access denied|权限不足|WinUSB|flashloader/i.test(text)) {
              driverReadyRef.current = false
              setDriverReady(false)
              setDriverState('missing')
              setDriverChecked(true)
              setDriverChecking(false)
              setFuseRequired(null)
              setFuseChecking(false)
              setError(null)
              pushLog(`[驱动权限不足] ${text}，已回到驱动安装页`)
            } else {
              setError(text)
              pushLog(`[错误] ${text}`)
            }
            break
          }
          case 'driver': {
            const d = msg.data as { ok: boolean; note: string; steps: string[] }
            setDriverNote(d.note)
            setDriverSteps(d.steps ?? [])
            setDriverState(d.ok ? 'launched' : 'missing')
            pushLog(d.note)
            break
          }
          case 'driver_install': {
            const d = msg.data as {
              phase: 'starting' | 'done'
              ok: boolean
              note: string
              steps?: string[]
              log?: string[]
            }
            setDriverInstallNote(d.note)
            if (d.steps) setDriverSteps(d.steps)
            if (d.phase === 'starting') {
              setDriverInstalling(true)
              setDriverInstallLog([])
            } else {
              setDriverInstalling(false)
              setDriverInstallLog(d.log ?? [])
              if (d.ok) {
                // Backend re-probes immediately after a successful install.
                // Show the checking spinner so the wait does not look frozen.
                checkedDriverRef.current = true
                setDriverChecking(true)
              } else {
                setDriverState('missing')
              }
            }
            pushLog(d.note)
            break
          }
          case 'update': {
            const d = msg.data as UpdateInfo
            setUpdateInfo(d)
            if (d.newer) pushLog(`[更新] 发现新版本 ${d.latest}（当前 ${d.current}）`)
            break
          }
          case 'self_check': {
            const d = msg.data as SelfCheck
            setSelfCheck(d)
            pushLog(`[自检] 结论：${d.ok ? '通过' : '有异常'}`)
            break
          }
          case 'serial': {
            const d = msg.data as SerialInfo
            setSerialInfo(d)
            pushLog(
              d.blocked
                ? `[警告] 序列号 ${d.serial} 属于不支持刷写的批次（91–94）`
                : `[设备] 序列号 ${d.serial}`,
            )
            break
          }
          case 'driver_ok': {
            const ok = msg.data === true
            driverInFlightRef.current = false
            if (driverTimerRef.current !== null) {
              window.clearTimeout(driverTimerRef.current)
              driverTimerRef.current = null
            }
            setDriverChecking(false)
            setDriverChecked(true)
            if (ok) {
              driverReadyRef.current = true
              setDriverReady(true)
              setDriverState('ok')
              pushLog('驱动已就绪，设备可以访问')
              if (!fuseCheckDoneRef.current) {
                setFuseChecking(true)
                pushLog('驱动检查通过，开始检查熔丝')
              }
            } else if (msg.data === false && driverReadyRef.current) {
              // Transient USB hiccup after a successful check must not send
              // the UI back to the install page.
              setDriverReady(true)
              setDriverState('ok')
              pushLog('驱动状态短暂波动，按已通过处理')
            } else if (msg.data === false) {
              driverReadyRef.current = false
              setDriverReady(false)
              setDriverState('missing')
              pushLog('设备打不开：需要先装 WinUSB 驱动（点下面的「一键装驱动」）')
            } else {
              driverReadyRef.current = false
              setDriverReady(false)
              setDriverState('unknown')
              pushLog('当前不在 SDP，跳过驱动检查')
            }
            break
          }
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
          case 'fuse_status': {
            const status = msg.data as FuseStatus
            if (status.burned !== null) {
              fuseBurnedRef.current = status.burned
              const nextState: DeviceState = status.burned ? 'sdp_fused' : 'sdp_unfused'
              seenSdpStateRef.current = nextState
              setProbe((prev) =>
                prev
                  ? {
                      ...prev,
                      state: nextState,
                      label: status.burned
                        ? '已进入 SDP（熔丝已烧，OCOTP 读取确认）'
                        : '已进入 SDP（熔丝未烧，OCOTP 读取确认）',
                    }
                  : prev,
              )
              setFuseRequired(
                status.burned
                  ? null
                  : 'OCOTP FIELD_RETURN 未烧。补丁固件需要永久烧掉此熔丝才能启动。',
              )
              fuseCheckDoneRef.current = true
              setFuseCheckDone(true)
              setFuseChecking(false)
              pushLog(status.burned ? 'OCOTP 确认熔丝已烧' : 'OCOTP 确认熔丝未烧')
            } else {
              const note = String(status.note ?? '读取失败，按产品名判断')
              pushLog(`[熔丝检查] ${note}`)
              if (/设备打不开|Access denied|权限不足|WinUSB/i.test(note)) {
                driverReadyRef.current = false
                setDriverReady(false)
                setDriverState('missing')
                setDriverChecked(true)
                setDriverChecking(false)
                setFuseRequired(null)
                setFuseChecking(false)
                pushLog('熔丝检查发现驱动权限不足，已回到驱动安装页')
              }
            }
            break
          }
          case 'fuse_required':
            setFlashing(false)
            setBackingUp(false)
            setBackupProgress(null)
            burningFuseRef.current = false
            setBurningFuse(false)
            setFuseSkipped(false)
            setFuseChecking(false)
            setFuseRequired(String(msg.data))
            pushLog(`[需要烧熔丝] ${msg.data}`)
            break
          case 'fuse_done': {
            const st = msg.data as Probe
            fuseBurnedRef.current = true
            burningFuseRef.current = false
            setBurningFuse(false)
            setFuseRequired(null)
            setFuseSkipped(false)
            setFuseChecking(false)
            fuseCheckDoneRef.current = false
            setFuseCheckDone(false)
            setProbe(st)
            seenSdpStateRef.current = st.state
            // Product name changes SP Blank -> FR Blank after burn; Windows
            // treats it as a new device and the WinUSB binding must be redone.
            checkedDriverRef.current = false
            driverReadyRef.current = false
            setDriverChecking(true)
            setDriverChecked(false)
            setDriverReady(false)
            setDriverState('unknown')
            pushLog('熔丝已烧，产品名变为 FR Blank：需要重新检查并可能重装 WinUSB')
            break
          }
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
    send({ cmd: 'info' })
  }, [send])

  const flash = useCallback(
    (firmware: number) => {
      setFlashing(true)
      setFinished(false)
      setError(null)
      setProgress(0)
      setDoneInfo(null)
      setFuseRequired(null)
      send({ cmd: 'flash', firmware, bt_name: btNameMode, usb_name: usbNameMode, bt_suffix: btSuffix, bt_custom: btCustom, usb_custom: usbCustom })
    },
    [send, btNameMode, usbNameMode, btSuffix, btCustom, usbCustom],
  )

  const recoverAppB = useCallback(() => {
    setError(null)
    send({ cmd: 'recover_app_b' })
  }, [send])

  const installDriver = useCallback(() => send({ cmd: 'install_driver' }), [send])
  const installDriverManual = useCallback(() => send({ cmd: 'open_zadig' }), [send])
  const recheckDriver = useCallback(() => {
    if (driverTimerRef.current !== null) {
      window.clearTimeout(driverTimerRef.current)
      driverTimerRef.current = null
    }
    driverTimerRef.current = window.setTimeout(() => {
      driverTimerRef.current = null
      driverInFlightRef.current = false
      setDriverChecking(false)
      setDriverChecked(true)
      setDriverState('missing')
      pushLog('驱动检查超时（15 秒），已跳到驱动安装页，可手动重试')
    }, 15000)
    driverInFlightRef.current = true
    setDriverChecking(true)
    send({ cmd: 'check_driver' })
  }, [pushLog, send])

  const confirmDriverReady = useCallback(() => {
    if (driverTimerRef.current !== null) {
      window.clearTimeout(driverTimerRef.current)
      driverTimerRef.current = null
    }
    driverInFlightRef.current = false
    checkedDriverRef.current = true
    driverReadyRef.current = true
    setDriverChecking(false)
    setDriverChecked(true)
    setDriverReady(true)
    setDriverState('ok')
    setDriverNote('已手动确认 WinUSB 驱动')
    if (!fuseCheckDoneRef.current) setFuseChecking(true)
    pushLog('已手动确认 WinUSB 驱动，继续检查熔丝')
  }, [pushLog])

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
      setFuseRequired(null)
      send({ cmd: 'flash_file', path })
    },
    [send],
  )

  const cancelTask = useCallback(() => {
    send({ cmd: 'cancel' })
  }, [send])

  const burnFuse = useCallback(() => {
    if (burningFuseRef.current) return
    burningFuseRef.current = true
    setBurningFuse(true)
    setError(null)
    setFuseRequired(null)
    send({ cmd: 'burn_fuse' })
  }, [send])

  const skipFuse = useCallback(() => {
    setError(null)
    setFuseRequired(null)
    setFuseSkipped(true)
    pushLog('已跳过烧熔丝，可以先备份；刷补丁固件时会再次要求确认')
  }, [pushLog])

  const clearFuseBurned = useCallback(() => {
    fuseBurnedRef.current = false
    send({ cmd: 'reset_fuse_state' })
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
    setFuseRequired(null)
    setFuseChecking(false)
    burningFuseRef.current = false
    setBurningFuse(false)
    fuseCheckDoneRef.current = false
    setFuseCheckDone(false)
    setFuseSkipped(false)
    seenSdpStateRef.current = null
    checkedFuseRef.current = false
    checkedDriverRef.current = false
    driverReadyRef.current = false
    setDriverChecking(false)
    setDriverChecked(false)
    setDriverReady(false)
    setDriverState('unknown')
    setDriverInstalling(false)
    setDriverInstallNote('')
    setDriverInstallLog([])
  }, [])

  let phase: Phase = 'idle'
  if (finished) phase = 'done'
  else if (error) phase = 'error'
  // Burning the fuse re-enumerates the USB device (state briefly "none").
  // Pin the UI to the fuse page until fuse_done arrives, otherwise it falls
  // through to the "enter SDP" page and back.
  else if (burningFuse) phase = 'fuse'
  // Driver check must outrank fuse check: otherwise the fuse animation can
  // start before the driver result arrives and the UI bounces back a step.
  else if (started && SDP_STATES.includes(probe?.state ?? 'none')) {
    if (!driverChecked || (driverChecking && !driverReady)) phase = 'driver_check'
    else if (!driverReady) phase = 'driver_missing'
    else if (fuseChecking) phase = 'fuse_check'
    else if (fuseRequired) phase = 'fuse'
    else if (flashing) phase = 'flashing'
    else if (backingUp) phase = 'backup'
    else if (pendingImage) phase = 'confirm_image'
    else if (!fuseCheckDone && !fuseSkipped) phase = 'fuse_check'
    else if (probe?.state === 'sdp_unfused' && !fuseSkipped) phase = 'fuse'
    else phase = 'firmware'
  } else if (driverChecking) phase = 'driver_check'
  else if (fuseChecking) phase = 'fuse_check'
  else if (
    fuseRequired &&
    started &&
    SDP_STATES.includes(probe?.state ?? 'none')
  )
    phase = 'fuse'
  else if (flashing) phase = 'flashing'
  else if (backingUp) phase = 'backup'
  else if (pendingImage) phase = 'confirm_image'
  else if (started) phase = 'sdp'

  useEffect(() => {
    send({ cmd: 'client_log', phase })
  }, [phase, send])

  useEffect(() => {
    if (phase === 'driver_check' && !driverInFlightRef.current) {
      // 每次都重新发：之前用一次性 guard，一旦本次结果丢失就永远卡在转圈
      driverInFlightRef.current = true
      setDriverChecking(true)
      send({ cmd: 'check_driver' })
    }
  }, [phase, send])

  useEffect(() => {
    if (phase === 'fuse_check' && !checkedFuseRef.current) {
      checkedFuseRef.current = true
      send({ cmd: 'check_fuse' })
    }
  }, [phase, send])

  const previewParam =
    typeof window === 'undefined'
      ? null
      : new URLSearchParams(window.location.search).get('preview')
  const previewPhase = PREVIEW_PHASES.includes(previewParam as Phase)
    ? (previewParam as Phase)
    : null
  const previewProbe: Probe =
    previewPhase === 'sdp'
      ? {
          state: 'stadia_boot',
          label: 'Stadia bootloader（预览）',
          backend: 'preview',
          devices: [],
        }
      : previewPhase === 'done'
        ? {
            state: 'xbox',
            label: 'Xbox 360 手柄（刷写完成）',
            backend: 'preview',
            devices: [],
          }
        : {
            state: 'sdp_fused',
            label: '已进入 SDP（熔丝已烧，可直接 flashloader）',
            backend: 'preview',
            devices: [
              {
                vid: '1fc9',
                pid: '0135',
                product: 'FR Blank RT Family',
                serial: '',
              },
            ],
          }
  const previewImage: ImageInfo = {
    path: '/preview/bruce_pvt_xbox.bin',
    name: 'bruce_pvt_xbox.bin',
    size: 452 * 1024,
    sha256: '452fef2863979e7e452fef2863979e7e452fef2863979e7e452fef2863979e7e',
    bootable: true,
    slot: 0,
    partition: 'App A',
    reset_handler: '0x60040000',
  }

  return {
    probe: previewPhase ? previewProbe : probe,
    connected: previewPhase ? true : connected,
    phase: previewPhase === 'fuse_burning' ? 'fuse' : (previewPhase ?? phase),
    progress: previewPhase === 'flashing' ? 60 : progress,
    logs,
    error: previewPhase === 'error' ? '演示：刷写被中断，可以从头再试一次。' : error,
    logFile,
    backupProgress:
      previewPhase === 'backup'
        ? { done: 320, total: 1024, rate_kb: 18, eta_s: 39 }
        : backupProgress,
    lastBackup,
    pendingImage:
      previewPhase === 'confirm_image' ? previewImage : pendingImage,
    doneInfo,
    burningFuse: previewPhase === 'fuse_burning' ? true : burningFuse,
    fuseRequired:
      previewPhase === 'fuse'
        ? '演示：检测到 FIELD_RETURN 未烧，请选择是否现在烧熔丝。'
        : previewPhase === 'fuse_burning'
          ? '演示：正在烧写 FIELD_RETURN 熔丝…'
          : fuseRequired,
    start,
    flash,
    startBackup,
    uploadImage,
    openFolder,
    flashImage,
    dismissImage,
    cancelTask,
    burnFuse,
    skipFuse,
    clearFuseBurned,
    installDriver,
    installDriverManual,
    driverInstalling,
    driverInstallNote,
    driverInstallLog,
    recheckDriver,
    confirmDriverReady,
    driverState:
      previewPhase === 'driver_missing'
        ? 'missing'
        : previewPhase === 'driver_check'
          ? 'unknown'
          : driverState,
    driverNote,
    driverSteps,
    serialInfo,
    btNameMode,
    setBtNameMode,
    usbNameMode,
    setUsbNameMode,
    btSuffix,
    setBtSuffix,
    btCustom,
    setBtCustom,
    usbCustom,
    setUsbCustom,
    updateInfo,
    selfCheck,
    recoverAppB,
    reset,
  }
}
