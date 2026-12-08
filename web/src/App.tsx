import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ComponentProps,
  type CSSProperties,
  type KeyboardEvent,
  type ReactNode,
} from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import BlurText from './components/reactbits/BlurText'
import DotField from './components/reactbits/DotField'
import GradientText from './components/reactbits/GradientText'
import Magnet from './components/reactbits/Magnet'
import SpotlightCard from './components/reactbits/SpotlightCard'
import './components/reactbits/reactbits-theme.css'
import { ShinyButton } from './components/ShinyButton'
import { PREVIEW_PHASES, useFlasher } from './hooks/useFlasher'
import { cn } from './lib/utils'
import { windowControls } from './lib/windowControls'
import { APP_VERSION } from './version'
import imgUnplug from './assets/unlock/unplug.svg'
import imgPlugMenu from './assets/unlock/plug-menu.svg'
import imgFourButtons from './assets/unlock/four-buttons.svg'
import appMark from './assets/app-mark.png'
import zadigListAll from './assets/driver/zadig-list-all.jpg'
import zadigSelectDevice from './assets/driver/zadig-select-device.jpg'
import zadigReinstall from './assets/driver/zadig-reinstall.jpg'

type Firmware = {
  id: number
  name: string
  tag: string
  desc: string
  becomes: string
  tint: string
  platform?: string
  features: string[]
  badge?: string
}

// All builds share the same feature set, including 3.5mm headset support
// over wired USB (MSOS composite descriptor on options 1/2, native on option 3).
const COMMON_FEATURES = ['蓝牙震动', '1000Hz', '双模式去死区', '有线模式耳机可用']

// 选择非 Xbox 固件时展示的通用卡片：只说明"这是 Xbox 固件"，不暴露上次的具体组合
const XBOX_GENERIC_CARD: Firmware = {
  id: 0,
  name: 'Xbox 固件',
  tag: '可切换',
  desc: '包含圆形/方形死区、助理/截图键映射、设备名称等选项，点此切回继续选择',
  becomes: '045E:02F0 · Xbox 手柄',
  tint: '66, 133, 244',
  platform: 'Xbox 固件',
  features: COMMON_FEATURES,
}

const FIRMWARES: Firmware[] = [
  {
    id: 1,
    name: '圆形死区 · 原厂（截图=Share）',
    tag: '推荐',
    desc: '外圈接近正圆。助理键无功能；截图键 = Share（Xbox 分享键），仅蓝牙下生效',
    becomes: '045E:02F0 · Xbox 手柄',
    tint: '66, 133, 244',
    platform: 'Xbox 固件',
    features: COMMON_FEATURES,
    badge: 'Xbox设备名',
  },
  {
    id: 2,
    name: '圆形死区 · L3/R3（摇杆按下）',
    tag: '摇杆按下',
    desc: '圆形手感。助理键 = 左摇杆按下（L3），截图键 = 右摇杆按下（R3），有线与蓝牙都生效',
    becomes: '045E:02F0 · Xbox 手柄',
    tint: '66, 133, 244',
    platform: 'Xbox 固件',
    features: COMMON_FEATURES,
    badge: 'L3/R3 摇杆按下',
  },
  {
    id: 3,
    name: '方形死区 · 原厂（截图=Share）',
    tag: '方形包络',
    desc: '保留原厂方形包络，对角可到 1.41。助理键无功能；截图键 = Share（Xbox 分享键），仅蓝牙下生效',
    becomes: '045E:02F0 · Xbox 手柄',
    tint: '251, 188, 4',
    platform: 'Xbox 固件',
    features: COMMON_FEATURES,
    badge: 'Xbox设备名',
  },
  {
    id: 4,
    name: '方形死区 · L3/R3（摇杆按下）',
    tag: '方形 + 摇杆按下',
    desc: '方形包络。助理键 = 左摇杆按下（L3），截图键 = 右摇杆按下（R3），有线与蓝牙都生效',
    becomes: '045E:02F0 · Xbox 手柄',
    tint: '251, 188, 4',
    platform: 'Xbox 固件',
    features: COMMON_FEATURES,
    badge: 'L3/R3 摇杆按下',
  },
  {
    id: 5,
    name: 'Stadia 模式 + 1000Hz',
    tag: '原版固件',
    desc: '修改版 Stadia 固件，在原版固件上解锁功能',
    becomes: '18D1:9400 · Stadia',
    tint: '234, 67, 53',
    features: COMMON_FEATURES,
  },
  {
    id: 6,
    name: '官方原厂镜像',
    tag: '回滚',
    desc: '完全恢复出厂 Stadia，用于撤销所有改动',
    becomes: '18D1:9400 · Stadia',
    tint: '158, 158, 158',
    features: COMMON_FEATURES,
  },
]

const STEPS = [
  { key: 'connect', label: '连接手柄' },
  { key: 'sdp', label: '进入 SDP' },
  { key: 'pick', label: '选择固件' },
  { key: 'flash', label: '刷写验收' },
] as const

const UNLOCK_STEPS = [
  {
    img: imgUnplug,
    title: '拔掉 USB 线，让手柄关机',
    note: '如果灯又亮起，长按 Stadia 键 4 秒关机',
  },
  {
    img: imgPlugMenu,
    title: '按住 ··· 不放，同时把线插上',
    note: '状态灯应保持熄灭；如果亮了，拔掉重来',
  },
  {
    img: imgFourButtons,
    title: '同时按一下 ··· + 助理 + A + Y',
    note: '按完手柄不会有任何反馈，这是正常的',
  },
] as const

/* ------------------------------------------------------------------ helpers */
const fmtSize = (b: number) =>
  b >= 1048576 ? `${(b / 1048576).toFixed(2)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`

const fmtTime = (s: number) =>
  s >= 60 ? `${Math.floor(s / 60)} 分 ${Math.round(s % 60)} 秒` : `${Math.round(s)} 秒`

/* ------------------------------------------------------------------ atoms */

function StatusDot({ tone }: { tone: 'idle' | 'live' | 'ok' | 'warn' | 'bad' }) {
  const color = {
    idle: 'bg-mist-500',
    live: 'bg-stadia-blue',
    ok: 'bg-ok',
    warn: 'bg-warn',
    bad: 'bg-danger',
  }[tone]
  return (
    <span className="relative flex h-2.5 w-2.5">
      <span
        className={cn(
          'absolute inset-0 rounded-full',
          color,
          tone !== 'idle' && 'animate-ping opacity-40',
        )}
      />
      <span className={cn('relative h-2.5 w-2.5 rounded-full', color)} />
    </span>
  )
}

/** Uniform 12×12 SVG icons so all three window buttons share one optical center. */
function WinIcon({ kind }: { kind: 'min' | 'max' | 'restore' | 'close' }) {
  const common = {
    width: 12,
    height: 12,
    viewBox: '0 0 12 12',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.3,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
  }
  if (kind === 'min') return <svg {...common}><path d="M2 6h8" /></svg>
  if (kind === 'max') return <svg {...common}><rect x="2.5" y="2.5" width="7" height="7" rx="0.5" /></svg>
  if (kind === 'restore') {
    return (
      <svg {...common}>
        <rect x="4" y="2" width="6" height="6" rx="0.5" />
        <path d="M7.8 8.2H2.8a.8.8 0 0 1-.8-.8V2.8" />
      </svg>
    )
  }
  return <svg {...common}><path d="M2.5 2.5l7 7M9.5 2.5l-7 7" /></svg>
}

/** 操作按钮：不使用磁吸动画，位置保持固定。 */
function MagButton(props: ComponentProps<typeof ShinyButton>) {
  return <ShinyButton {...props} />
}

/** React Bits BlurText: words resolve out of blur with spring motion. */
function BlurHeading({
  text,
  center = false,
  className,
}: {
  text: string
  center?: boolean
  className?: string
}) {
  return (
    <BlurText
      text={text}
      animateBy="words"
      direction="top"
      effect="blur"
      trigger="load"
      delay={42}
      stepDuration={0.52}
      blur={10}
      distance={18}
      className={cn(center && 'justify-center', className)}
    />
  )
}

function BlurCopy({
  text,
  center = false,
  className,
}: {
  text: string
  center?: boolean
  className?: string
}) {
  return (
    <BlurText
      text={text}
      animateBy="words"
      direction="top"
      effect="blur"
      trigger="load"
      delay={26}
      stepDuration={0.42}
      blur={6}
      distance={10}
      className={cn(center && 'justify-center', className)}
    />
  )
}

function StepRail({ active }: { active: number }) {
  return (
    <ol className="flex flex-col gap-1">
      {STEPS.map((s, i) => {
        const done = i < active
        const cur = i === active
        return (
          <li key={s.key} className="flex items-center gap-3 py-1.5">
            <span
              className={cn(
                'flex h-6 w-6 shrink-0 items-center justify-center rounded-full border font-mono text-[11px] transition-colors',
                done && 'border-ok/40 bg-ok/10 text-ok',
                cur && 'border-stadia-blue/60 bg-stadia-blue/15 text-stadia-blue',
                !done && !cur && 'border-white/10 text-mist-600',
              )}
            >
              {done ? '✓' : i + 1}
            </span>
            <span
              className={cn(
                'text-[13px] transition-colors',
                cur ? 'text-mist-100' : done ? 'text-mist-300' : 'text-mist-600',
              )}
            >
              {s.label}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

const PREVIEW_LABELS: Record<string, string> = {
  idle: '初始',
  sdp: 'SDP 指引',
  driver_check: '驱动检查',
  driver_missing: '驱动安装',
  fuse_check: '熔丝检查',
  fuse: '芯片熔丝',
  firmware: '选择固件',
  flashing: '正在刷写',
  backup: '备份进度',
  confirm_image: '确认镜像',
  done: '完成',
  error: '中断',
  backup_tool: '备份工具页',
}

function PreviewSwitcher() {
  const current = new URLSearchParams(window.location.search).get('preview') ?? ''
  const go = (key: string) => {
    const url = new URL(window.location.href)
    url.searchParams.set('preview', key)
    window.location.href = url.toString()
  }
  return (
    <div className="fixed bottom-4 right-4 z-[999] w-[240px] rounded-xl border border-stadia-blue/30 bg-[#0d1118]/95 p-3 shadow-2xl backdrop-blur">
      <div className="mb-2 flex items-center justify-between">
        <span className="font-mono text-[10px] uppercase tracking-[.18em] text-stadia-blue">
          页面预览
        </span>
        <button
          type="button"
          onClick={() => go('idle')}
          className="text-[10px] text-mist-500 hover:text-mist-200"
        >
          重置
        </button>
      </div>
      <div className="grid grid-cols-2 gap-1.5">
        {[...PREVIEW_PHASES, 'backup_tool'].map((key) => (
          <button
            key={key}
            type="button"
            onClick={() => go(key)}
            className={`rounded-md border px-2 py-1.5 text-left text-[11px] transition-colors ${
              current === key
                ? 'border-stadia-blue/60 bg-stadia-blue/20 text-stadia-blue'
                : 'border-white/10 text-mist-400 hover:bg-white/[.06]'
            }`}
          >
            {PREVIEW_LABELS[key] ?? key}
          </button>
        ))}
      </div>
    </div>
  )
}

function PickButton({
  active,
  onClick,
  children,
  disabled = false,
}: {
  active: boolean
  onClick: () => void
  children: ReactNode
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={active}
      className={cn(
        'rounded-lg border px-3 py-1.5 text-[12.5px] transition-colors',
        active
          ? 'border-white/25 bg-white/[.10] text-mist-100'
          : 'border-white/[.08] bg-white/[.03] text-mist-400 hover:bg-white/[.06]',
        disabled && 'cursor-not-allowed opacity-40 hover:bg-white/[.03]',
      )}
    >
      {children}
    </button>
  )
}

function FirmwareCard({
  fw,
  selected,
  onSelect,
}: {
  fw: Firmware
  selected: boolean
  onSelect: () => void
}) {
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onSelect()
    }
  }

  const mix = selected ? 18 : 7
  const surface = `color-mix(in srgb, rgba(13, 14, 19, 0.86) ${100 - mix}%, rgb(${fw.tint}) ${mix}%)`
  const border = selected ? `rgba(${fw.tint}, 0.55)` : 'rgba(255, 255, 255, 0.08)'
  const glow = `rgba(${fw.tint}, ${selected ? 0.42 : 0.2})`

  return (
    <Magnet
      padding={28}
      magnetStrength={1.6}
      maxOffset={3}
      spring={{ stiffness: 200, damping: 22, mass: 0.9 }}
      wrapperClassName="w-full"
      innerClassName="w-full"
    >
      <SpotlightCard
        role="button"
        tabIndex={0}
        aria-pressed={selected}
        onClick={onSelect}
        onKeyDown={onKeyDown}
        theme="dark"
        spotlightColor={glow}
        intensity={selected ? 0.4 : 0.22}
        spotlightSize={300}
        borderGlow={selected ? 0.95 : 0.35}
        proximity={140}
        smoothing={0.22}
        ambient
        grain={0.05}
        className={cn(
          'app-card group relative w-full text-left backdrop-blur-xl',
          selected && 'shadow-glow-sm',
        )}
        style={
          {
            '--spotlight-card-surface': surface,
            '--spotlight-card-border': border,
          } as CSSProperties
        }
      >
        <div className="mb-1 flex items-center gap-2">
          <span className="text-[14px] font-medium text-mist-100">{fw.name}</span>
          <span className="rounded border border-white/10 bg-white/[.05] px-1.5 py-px font-mono text-[9.5px] uppercase tracking-wide text-mist-400">
            {fw.tag}
          </span>
          {selected && (
            <motion.span
              layoutId="firmware-selected"
              className="ml-auto h-1.5 w-1.5 rounded-full"
              style={{
                background: `rgb(${fw.tint})`,
                boxShadow: `0 0 10px 2px rgba(${fw.tint}, 0.7)`,
              }}
            />
          )}
        </div>
        <p className="text-[12px] leading-snug text-mist-400">{fw.desc}</p>
        <div className="mt-1.5 flex flex-wrap gap-1">
          {fw.platform && (
            <span
              className="rounded border px-1.5 py-px font-mono text-[9.5px] uppercase tracking-wide"
              style={{
                borderColor: `rgba(${fw.tint}, 0.4)`,
                color: `rgb(${fw.tint})`,
                background: `rgba(${fw.tint}, 0.08)`,
              }}
            >
              {fw.platform}
            </span>
          )}
          {fw.badge && (
            <span className="rounded border border-white/10 bg-white/[.04] px-1.5 py-px font-mono text-[9.5px] text-mist-400">
              {fw.badge}
            </span>
          )}
          {fw.features.map((feature) => (
            <span
              key={feature}
              className="rounded border border-white/10 bg-white/[.04] px-1.5 py-px font-mono text-[9.5px] text-mist-400"
            >
              {feature}
            </span>
          ))}
        </div>
        <p className="mt-1.5 font-mono text-[10.5px] text-mist-500">{fw.becomes}</p>
      </SpotlightCard>
    </Magnet>
  )
}

/* ------------------------------------------------------------------- app */

export default function App() {
  const f = useFlasher()
  const [selected, setSelected] = useState(1)
  // 1-4 是 Xbox 变体：先选死区形状，再选按键映射
  const shape: 'circle' | 'square' = selected <= 2 ? 'circle' : 'square'
  const keyMode: 'stock' | 'l3r3' = selected === 1 || selected === 3 ? 'stock' : 'l3r3'
  const pickShape = (next: 'circle' | 'square') =>
    setSelected(next === 'circle' ? (keyMode === 'l3r3' ? 2 : 1) : keyMode === 'l3r3' ? 4 : 3)
  const pickKeys = (next: 'stock' | 'l3r3') =>
    setSelected(shape === 'circle' ? (next === 'l3r3' ? 2 : 1) : next === 'l3r3' ? 4 : 3)
  const pickOther = (id: number) => setSelected(id)
  // 只有 1–4 是 Xbox 固件，名称选项对 Stadia 模式 / 原厂镜像不适用
  const isXboxFirmware = selected >= 1 && selected <= 4
  const suffixInputRef = useRef<HTMLInputElement | null>(null)
  const suffixComposingRef = useRef(false)
  const [lastXboxId, setLastXboxId] = useState(1)
  useEffect(() => {
    if (selected >= 1 && selected <= 4) setLastXboxId(selected)
  }, [selected])
  const [maximized, setMaximized] = useState(false)
  const [fuseChoice, setFuseChoice] = useState<'skip' | 'fuse'>('skip')
  const [fuseAck, setFuseAck] = useState(false)
  const [zadigOpen, setZadigOpen] = useState(false)
  const [exportedLog, setExportedLog] = useState('')
  const [toolPage, setToolPage] = useState<'none' | 'backup'>(
    () =>
      new URLSearchParams(window.location.search).get('preview') === 'backup_tool'
        ? 'backup'
        : 'none',
  )

  useEffect(() => {
    if (
      f.phase === 'backup' ||
      f.phase === 'confirm_image' ||
      f.phase === 'flashing'
    )
      setToolPage('none')
  }, [f.phase])

  // Decode the Zadig screenshots at startup so expanding the manual steps
  // the first time doesn't stall on image load + decode.
  useEffect(() => {
    for (const src of [zadigListAll, zadigSelectDevice, zadigReinstall]) {
      const img = new Image()
      img.src = src
      if (img.decode) img.decode().catch(() => {})
    }
  }, [])

  const fileRef = useRef<HTMLInputElement>(null)

  const toggleMaximize = () => {
    const api = windowControls()
    if (!api) return
    if (maximized) {
      void api.restore()
      setMaximized(false)
    } else {
      void api.maximize()
      setMaximized(true)
    }
  }

  const activeStep = useMemo(() => {
    if (f.phase === 'idle') return 0
    if (
      f.phase === 'sdp' ||
      f.phase === 'driver_check' ||
      f.phase === 'driver_missing' ||
      f.phase === 'fuse_check' ||
      f.phase === 'fuse'
    )
      return 1
    if (f.phase === 'firmware' || f.phase === 'confirm_image' || f.phase === 'backup') return 2
    return 3
  }, [f.phase])

  const device = f.probe?.devices[0]
  const inSdp = ['sdp_fused', 'sdp_unfused', 'sdp_unknown', 'flashloader'].includes(
    f.probe?.state ?? '',
  )
  const activeUnlockStep =
    f.probe?.state === 'stadia_boot'
      ? 3
      : f.probe?.state === 'none'
        ? 2
        : 1
  // flashloader 状态下同样可以使用工具页（刷写/备份本就运行在 flashloader 上）
  const toolReady =
    f.connected &&
    ['sdp_fused', 'sdp_unfused', 'sdp_unknown', 'flashloader'].includes(f.probe?.state ?? '') &&
    f.phase !== 'flashing' &&
    f.phase !== 'backup' &&
    f.phase !== 'done'
  const doneLabel =
    f.doneInfo?.state?.label ?? f.doneInfo?.becomes ?? FIRMWARES[selected - 1]?.becomes ?? ''

  const exportLog = async () => {
    try {
      const res = await fetch('/api/export-log', { method: 'POST' })
      const data = (await res.json()) as { ok: boolean; path: string }
      if (data.ok) setExportedLog(data.path)
    } catch {
      // The Desktop file is created by the local service; ignore UI errors.
    }
  }

  return (
    <div className="no-drag relative isolate h-full overflow-hidden">
      <DotField
        pattern="grid"
        dotRadius={1.15}
        dotSpacing={24}
        gradientFrom="#4285F4"
        gradientTo="#EA4335"
        gradientAngle={135}
        glowColor="#4285F4"
        glowRadius={190}
        glowIntensity={0.85}
        baseOpacity={0.2}
        waveAmplitude={0.35}
        sparkle
        speed={0.4}
        interactive
        opacity={0.72}
        style={{ position: 'absolute', inset: 0, zIndex: 0, pointerEvents: 'none' }}
      />
      <div className="pointer-events-none absolute inset-0 z-[1] bg-ink-950/55" />

      <div className="relative z-10 flex h-full flex-col">
      <header
        onDoubleClick={toggleMaximize}
        className="pywebview-drag-region relative flex h-11 shrink-0 select-none items-center justify-between bg-gradient-to-b from-ink-950/80 via-ink-950/35 to-transparent pl-3 pr-0"
      >
        <div className="flex items-center gap-2.5">
          <img
            src={appMark}
            alt="导出桌面日志"
            title="点击导出桌面日志"
            onClick={(e) => {
              e.stopPropagation()
              void exportLog()
            }}
            className="h-6 w-6 cursor-pointer object-contain"
          />
          <div className="flex items-baseline gap-2">
            <span className="text-[12.5px] font-medium text-mist-200">Stadia 刷机助手</span>
            <span className="font-mono text-[9.5px] text-mist-600">{APP_VERSION}</span>
          </div>
        </div>

        <div className="flex h-full items-center gap-2 pl-2">
          {device && (
            <span className="hidden rounded-full border border-white/[.07] bg-white/[.04] px-2.5 py-1 font-mono text-[10px] text-mist-500 sm:inline">
              {device.vid}:{device.pid}
            </span>
          )}
          <span className="hidden items-center gap-1.5 rounded-full border border-white/[.08] bg-white/[.04] px-2.5 py-1 font-mono text-[10px] text-mist-400 md:flex">
            <StatusDot
              tone={
                !f.connected
                  ? 'bad'
                  : f.phase === 'done'
                    ? 'ok'
                      : f.phase === 'error'
                        ? 'bad'
                        : f.probe?.state === 'xbox_bt_paired'
                          ? 'idle'
                          : f.phase === 'idle'
                            ? 'idle'
                            : 'live'
              }
            />
            {!f.connected ? '服务未连接' : f.probe?.label ?? '检测中'}
          </span>

          <div className="ml-0.5 flex h-full items-stretch">
            <button
              type="button"
              title="最小化"
              aria-label="最小化"
              onPointerDown={(e) => e.stopPropagation()}
              onClick={() => void windowControls()?.minimize()}
              className="flex h-full w-11 items-center justify-center text-mist-500 transition-colors hover:bg-white/[.07] hover:text-mist-100"
            >
              <WinIcon kind="min" />
            </button>
            <button
              type="button"
              title={maximized ? '还原' : '最大化'}
              aria-label={maximized ? '还原' : '最大化'}
              onPointerDown={(e) => e.stopPropagation()}
              onClick={toggleMaximize}
              className="flex h-full w-11 items-center justify-center text-mist-500 transition-colors hover:bg-white/[.07] hover:text-mist-100"
            >
              <WinIcon kind={maximized ? 'restore' : 'max'} />
            </button>
            <button
              type="button"
              title="关闭"
              aria-label="关闭"
              onPointerDown={(e) => e.stopPropagation()}
              onClick={() => void windowControls()?.close()}
              className="flex h-full w-11 items-center justify-center text-mist-500 transition-colors hover:bg-[#c42b1c] hover:text-white"
            >
              <WinIcon kind="close" />
            </button>
          </div>
        </div>
      </header>

      <main className="flex min-h-0 flex-1">
        <aside className="hidden w-[190px] shrink-0 flex-col justify-between border-r border-white/[.06] p-4 md:flex">
          <div>
            <div className="mb-4 font-mono text-[10px] uppercase tracking-[.18em] text-mist-600">
              流程
            </div>
            <StepRail active={activeStep} />
            <div className="mt-5">
              <div className="mb-2 font-mono text-[10px] uppercase tracking-[.18em] text-mist-600">
                工具
              </div>
              <div className="flex flex-col gap-1.5">
                <Magnet
                  padding={10}
                  magnetStrength={1.2}
                  maxOffset={2}
                  spring={{ stiffness: 180, damping: 24, mass: 0.9 }}
                  wrapperClassName="w-full"
                  innerClassName="w-full"
                >
                  <button
                    type="button"
                    disabled={!toolReady}
                    title={toolReady ? '备份或刷入本地镜像' : '请先进入 SDP 或让 flashloader 运行'}
                    onClick={() => setToolPage('backup')}
                    className="w-full rounded-lg border border-white/10 px-3 py-2 text-left text-[12px] text-mist-400 transition-colors hover:bg-white/[.05] disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    备份与镜像刷写入
                  </button>
                </Magnet>
                {!toolReady && (
                  <p className="mt-1 flex items-start gap-1.5 rounded-lg border border-warn/30 bg-warn/[.08] px-2 py-1.5 text-[11px] leading-relaxed text-warn">
                    <span aria-hidden="true">⚠</span>
                    <span>需先进入 SDP（或 flashloader 运行中）才能使用</span>
                  </p>
                )}
              </div>
            </div>
          </div>
          <div className="space-y-2 text-[11.5px] leading-relaxed text-mist-600">
            {f.updateInfo?.newer && (
              <a
                href={f.updateInfo.url}
                target="_blank"
                rel="noopener noreferrer"
                className="mb-2 block rounded-lg border border-ok/30 bg-ok/10 px-2.5 py-1.5 text-[11.5px] text-ok transition-colors hover:bg-ok/15"
              >
                发现新版本 v{f.updateInfo.latest}（当前 v{f.updateInfo.current}）→ 去下载
              </a>
            )}
            <a
              href="https://github.com/Lodolala/Stadia-Flasher"
              target="_blank"
              rel="noopener noreferrer"
              className="block text-mist-600 underline decoration-mist-600/40 underline-offset-2 transition-colors hover:text-mist-400"
            >
              · 跳转到 GitHub 项目
            </a>
            <p>· 全程只有烧熔丝不可逆</p>
            <p>· 刷写中不要拔线、断电</p>
            {f.serialInfo?.serial && (
              <p className="font-mono text-[10.5px] text-mist-500">SN {f.serialInfo.serial}</p>
            )}
            {exportedLog && (
              <p className="break-all font-mono text-[10px] text-mist-600">
                日志：{exportedLog}
              </p>
            )}
          </div>
        </aside>

        <section className="flex min-w-0 flex-1 flex-col">
          <div className="min-h-0 flex-1 overflow-y-auto p-6">
            <AnimatePresence mode="wait">
              <motion.div
                key={toolPage === 'backup' ? 'backup' : f.phase}
                initial={{ opacity: 0, y: 18, scale: 0.97, filter: 'blur(7px)' }}
                animate={{ opacity: 1, y: 0, scale: 1, filter: 'blur(0px)' }}
                exit={{ opacity: 0, y: -14, scale: 0.98, filter: 'blur(5px)' }}
                transition={{ type: 'spring', stiffness: 220, damping: 24, mass: 0.85 }}
                className="mx-auto flex h-full max-w-2xl flex-col"
              >
                {toolPage === 'backup' ? (
                  <div className="flex flex-1 flex-col justify-center">
                    <div className="flex items-center justify-between">
                      <BlurHeading
                        text="备份与镜像刷写入"
                        className="text-[22px] font-semibold tracking-tight"
                      />
                      <button
                        type="button"
                        onClick={() => setToolPage('none')}
                        className="rounded-lg border border-white/10 px-3 py-1.5 text-[12px] text-mist-400 transition-colors hover:bg-white/[.05]"
                      >
                        返回
                      </button>
                    </div>
                    <BlurCopy
                      text="备份走受限 flashloader 逐字读，约 20 分钟 / 1MB，可随时取消。刷入本地镜像会先解析分区和目标，确认后再写；想恢复出厂用「刷入官方原厂镜像」；刷完起不来（黑屏/马达长震）时用「救砖：切回 App B 启动」，它会切到原厂固件所在的 B 分区。"
                      className="mt-1.5 text-[13px] leading-relaxed text-mist-400"
                    />
                    <div className="mt-5 flex flex-wrap gap-2">
                      <MagButton variant="ghost" onClick={() => f.startBackup('b')}>
                        备份 App B（原厂）
                      </MagButton>
                      <MagButton variant="ghost" onClick={() => f.startBackup('a')}>
                        备份 App A
                      </MagButton>
                      <MagButton variant="ghost" onClick={() => f.flash(6)}>
                        刷入官方原厂镜像（回滚）
                      </MagButton>
                      <MagButton variant="ghost" onClick={f.recoverAppB}>
                        救砖：切回 App B 启动
                      </MagButton>
                      <MagButton variant="ghost" onClick={() => fileRef.current?.click()}>
                        刷入本地镜像
                      </MagButton>
                      <input
                        ref={fileRef}
                        type="file"
                        accept=".bin"
                        className="hidden"
                        onChange={(e) => {
                          const picked = e.target.files?.[0]
                          if (picked) void f.uploadImage(picked)
                          e.target.value = ''
                        }}
                      />
                    </div>
                    {f.lastBackup && (
                      <div className="mt-4 rounded-lg border border-ok/25 bg-ok/[.06] px-3 py-2 text-[11.5px] text-ok">
                        <div className="flex items-center justify-between gap-3">
                          <span>备份已保存</span>
                          <button
                            type="button"
                            onClick={() => f.openFolder(f.lastBackup!.path)}
                            className="rounded-md border border-ok/30 px-2 py-0.5 text-[11px] transition-colors hover:bg-ok/10"
                          >
                            打开所在文件夹
                          </button>
                        </div>
                        <div className="mt-1 break-all font-mono text-[10.5px] opacity-80">
                          {f.lastBackup.path}
                        </div>
                        <div className="mt-0.5 break-all font-mono text-[10px] opacity-60">
                          SHA256 {f.lastBackup.sha256}
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <>
                {f.phase === 'idle' && (
                  <div className="flex flex-1 flex-col items-center justify-center px-6 text-center">
                    <GradientText
                      colors={[
                        '#FFFFFF',
                        '#4285F4',
                        '#34A853',
                        '#FBBC04',
                        '#EA4335',
                        '#FFFFFF',
                      ]}
                      animationSpeed={7}
                      variant="linear"
                      angle={135}
                      glow={0.35}
                      className="text-balance text-[36px] font-semibold leading-[1.18] tracking-tight sm:text-[42px]"
                    >
                      把手柄插上，剩下的交给它
                    </GradientText>
                    <BlurCopy
                      text="用能传数据的 USB-C 线直插电脑本体。检测到设备后会带你一步步进 SDP、选固件、刷写。"
                      center
                      className="mx-auto mt-5 max-w-lg text-balance text-[13.5px] leading-relaxed text-mist-400"
                    />
                  </div>
                )}

                {f.phase === 'sdp' && (
                  <div className="flex flex-1 flex-col justify-start">
                    <BlurHeading
                      text="进入 SDP 模式"
                      className="text-[22px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text="手柄有电池，必须先拔线断电，再按住 ··· 插线。三步按顺序来。"
                      className="mt-1.5 text-[13px] leading-relaxed text-mist-400"
                    />

                    <ol className="mt-5 space-y-3">
                      {UNLOCK_STEPS.map((s, i) => {
                        const active = i + 1 === activeUnlockStep
                        return (
                          <li key={i}>
                            <Magnet
                              padding={20}
                              magnetStrength={1.4}
                              maxOffset={2}
                              spring={{ stiffness: 180, damping: 24, mass: 0.9 }}
                              wrapperClassName="w-full"
                              innerClassName="w-full"
                            >
                              <SpotlightCard
                                className={cn(
                                  'app-step flex items-center gap-4',
                                  active && 'border border-stadia-blue/50 bg-stadia-blue/[.08]',
                                )}
                                spotlightColor="rgba(66,133,244,.22)"
                                intensity={active ? 0.3 : 0.18}
                                spotlightSize={260}
                                borderGlow={active ? 0.6 : 0.3}
                                proximity={120}
                                ambient
                                style={
                                  {
                                    '--spotlight-card-surface': active ? '#16233a' : '#101014',
                                  } as CSSProperties
                                }
                              >
                                <img
                                  src={s.img}
                                  alt=""
                                  className="h-[84px] w-[112px] shrink-0 rounded-lg object-cover"
                                />
                                <div className="flex min-w-0 flex-col">
                                  <div className="flex items-center gap-2">
                                    <span
                                      className={cn(
                                        'flex h-5 w-5 shrink-0 items-center justify-center rounded-full font-mono text-[11px]',
                                        active
                                          ? 'bg-stadia-blue/25 text-stadia-blue'
                                          : 'bg-white/10 text-mist-600',
                                      )}
                                    >
                                      {i + 1}
                                    </span>
                                    <span className="text-[13.5px] leading-snug text-mist-100">
                                      {s.title}
                                    </span>
                                    {active && (
                                      <span className="rounded-full bg-stadia-blue/20 px-2 py-0.5 text-[10px] text-stadia-blue">
                                        当前
                                      </span>
                                    )}
                                  </div>
                                  <div className="mt-1 text-[11.5px] leading-relaxed text-mist-500">
                                    {s.note}
                                  </div>
                                </div>
                              </SpotlightCard>
                            </Magnet>
                          </li>
                        )
                      })}
                    </ol>

                  </div>
                )}

                {f.phase === 'firmware' && (
                  <div className="flex flex-1 flex-col justify-start">
                    <BlurHeading
                      text={inSdp ? '已进入 SDP' : '选择固件'}
                      className="text-[22px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text="不确定就选第一个。刷完可以随时改用别的。"
                      className="mt-1.5 text-[13px] text-mist-400"
                    />
                    {f.serialInfo && (
                      <div
                        className={
                          f.serialInfo.blocked
                            ? 'mt-3 rounded-lg border border-red/40 bg-red/10 px-3 py-2 text-[12px] leading-relaxed text-red'
                            : 'mt-3 rounded-lg border border-white/[.06] bg-white/[.03] px-3 py-2 text-[12px] text-mist-400'
                        }
                      >
                        {f.serialInfo.blocked
                          ? `序列号 ${f.serialInfo.serial} 属于不支持的批次（前缀 91–94），不能刷写，请停止操作。`
                          : `手柄序列号：${f.serialInfo.serial}`}
                      </div>
                    )}

                    <div className="mt-4 space-y-2">
                      {isXboxFirmware ? (
                        <>
                          <div className="pt-1 font-mono text-[10px] uppercase tracking-[.18em] text-mist-600">
                            Xbox 固件
                          </div>
                      <div className="app-panel rounded-xl border border-white/[.06] px-3.5 py-3">
                        <div className="flex items-center justify-between">
                          <div className="font-mono text-[10px] uppercase tracking-[.18em] text-mist-600">
                            0 · 设备名称
                          </div>
                          {!isXboxFirmware && (
                            <span className="text-[11px] text-mist-600">该固件不是 Xbox 身份，名称选项不适用</span>
                          )}
                        </div>
                        <div className="mt-2 flex flex-wrap gap-2">
                          <PickButton
                            active={f.btNameMode === 'stadia'}
                            onClick={() => f.setBtNameMode('stadia')}
                            disabled={!isXboxFirmware}
                          >
                            蓝牙 Stadia-编号
                          </PickButton>
                          <PickButton
                            active={f.btNameMode === 'xbox'}
                            onClick={() => f.setBtNameMode('xbox')}
                            disabled={!isXboxFirmware}
                          >
                            蓝牙 Xbox-编号
                          </PickButton>
                          <PickButton
                            active={f.btNameMode === 'fixed'}
                            onClick={() => f.setBtNameMode('fixed')}
                            disabled={!isXboxFirmware}
                          >
                            蓝牙 Xbox Wireless Controller
                          </PickButton>
                        </div>
                        <div className="mt-3 flex flex-wrap gap-2">
                          <PickButton
                            active={f.usbNameMode === 'stock'}
                            onClick={() => f.setUsbNameMode('stock')}
                            disabled={!isXboxFirmware}
                          >
                            有线 Stadia Controller
                          </PickButton>
                          <PickButton
                            active={f.usbNameMode === 'xbox'}
                            onClick={() => f.setUsbNameMode('xbox')}
                            disabled={!isXboxFirmware}
                          >
                            有线 Xbox Wireless Controller
                          </PickButton>
                        </div>
                        {f.serialInfo?.serial && (
                          <div className="mt-2 rounded-lg border border-white/[.06] bg-white/[.03] px-2.5 py-1.5 font-mono text-[11.5px] text-mist-400">
                            手柄序列号：{f.serialInfo.serial}
                            <span className="text-mist-600">（编号取后 4 位：{f.serialInfo.serial.slice(-4).toUpperCase()}）</span>
                          </div>
                        )}
                        {!f.serialInfo?.serial && (
                          <div className="mt-2 rounded-lg border border-warn/30 bg-warn/[.08] px-2.5 py-2 text-[11.5px] leading-relaxed text-warn">
                            当前读不到序列号（已在 SDP / flashloader 模式时无法读取）。
                            序列号印在<b>手柄背面右下角</b>的标签上，取<b>后 4 位</b>填到下方；也可以按自己喜好随便填 4 位。
                          </div>
                        )}
                        <div className="mt-3 text-[11px] leading-relaxed text-mist-600">
                          改名后若设备管理器仍显示旧名字，稍等片刻会自动刷新；拔插一次手柄也可以让它更快更新。
                        </div>
                        <div className="mt-2 flex items-center gap-2">
                          <span className="text-[11.5px] text-mist-500">编号后缀</span>
                          <input
                            ref={suffixInputRef}
                            defaultValue={f.btSuffix}
                            onCompositionStart={() => {
                              suffixComposingRef.current = true
                            }}
                            onChange={(e) => {
                              const clean = e.target.value.replace(/[^A-Za-z0-9]/g, '')
                              if (suffixComposingRef.current) {
                                // 组合期间绝不能碰 DOM：一改就会打断输入法，把已输入的字符吃掉
                                f.setBtSuffix(clean)
                                return
                              }
                              if (e.target.value !== clean) e.target.value = clean
                              f.setBtSuffix(clean.slice(0, 4))
                            }}
                            onCompositionEnd={(e) => {
                              suffixComposingRef.current = false
                              const el = e.target as HTMLInputElement
                              // 等输入法把字符真正提交到 DOM 后再过滤、截断
                              window.requestAnimationFrame(() => {
                                const clean = el.value.replace(/[^A-Za-z0-9]/g, '').slice(0, 4)
                                el.value = clean
                                f.setBtSuffix(clean)
                              })
                            }}
                            onBlur={(e) => {
                              const el = e.target as HTMLInputElement
                              el.value = el.value.replace(/[^A-Za-z0-9]/g, '').slice(0, 4)
                              f.setBtSuffix(el.value)
                            }}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') e.preventDefault()
                            }}
                            placeholder={f.serialInfo?.serial ? f.serialInfo.serial.slice(-4) : 'SYDK'}
                            maxLength={12}
                            className="w-20 rounded-md border border-white/10 bg-black/30 px-2 py-1 font-mono text-[12px] text-mist-200 placeholder:text-mist-600 focus:border-white/25 focus:outline-none"
                          />
                          <span className="text-[11px] leading-relaxed text-mist-600">
                            仅限英文大小写字母和数字，最多 4 位；留空则用序列号后 4 位
                          </span>
                        </div>
                      </div>

                      <div className="app-panel rounded-xl border border-white/[.06] px-3.5 py-3">
                        <div className="font-mono text-[10px] uppercase tracking-[.18em] text-mist-600">
                          1 · 死区形状
                        </div>
                        <div className="mt-2 flex gap-2">
                          <PickButton active={shape === 'circle'} onClick={() => pickShape('circle')}>
                            圆形（推荐）
                          </PickButton>
                          <PickButton active={shape === 'square'} onClick={() => pickShape('square')}>
                            方形（原厂手感）
                          </PickButton>
                        </div>
                        <div className="mt-3.5 font-mono text-[10px] uppercase tracking-[.18em] text-mist-600">
                          2 · 助理 / 截图键
                        </div>
                        <div className="mt-2 flex gap-2">
                          <PickButton active={keyMode === 'stock'} onClick={() => pickKeys('stock')}>
                            原厂（截图键 = Share）
                          </PickButton>
                          <PickButton active={keyMode === 'l3r3'} onClick={() => pickKeys('l3r3')}>
                            L3 / R3（左右摇杆按下）
                          </PickButton>
                        </div>
                      </div>

                      <FirmwareCard fw={FIRMWARES[selected - 1]} selected onSelect={() => undefined} />
                        </>
                      ) : (
                        <div className="space-y-2">
                          <div className="pt-1 font-mono text-[10px] uppercase tracking-[.18em] text-mist-600">
                            Xbox 固件
                          </div>
                          <FirmwareCard
                            fw={XBOX_GENERIC_CARD}
                            selected={false}
                            onSelect={() => pickOther(lastXboxId)}
                          />
                          <p className="px-1 text-[11px] leading-relaxed text-mist-600">
                            已选择下方「{FIRMWARES[selected - 1]?.name}」。点上面的卡片切回 Xbox 固件，
                            那里才有死区形状 / 助理截图键 / 设备名称选项。
                          </p>
                        </div>
                      )}

                      <div className="pt-1 font-mono text-[10px] uppercase tracking-[.18em] text-mist-600">
                        其他
                      </div>
                      {FIRMWARES.filter((fw) => fw.id >= 5).map((fw) => (
                        <FirmwareCard
                          key={fw.id}
                          fw={fw}
                          selected={selected === fw.id}
                          onSelect={() => pickOther(fw.id)}
                        />
                      ))}
                    </div>
                  </div>
                )}

                {f.phase === 'backup' && (
                  <div className="flex flex-1 flex-col justify-center">
                    <div className="mb-1 flex items-end justify-between">
                      <BlurHeading
                        text="正在备份"
                        className="text-[22px] font-semibold tracking-tight"
                      />
                      <span className="font-mono text-[13px] text-mist-400">
                        {f.backupProgress
                          ? `${Math.round((f.backupProgress.done / Math.max(f.backupProgress.total, 1)) * 100)}%`
                          : '0%'}
                      </span>
                    </div>
                    <div className="relative mt-3 h-1.5 overflow-hidden rounded-full bg-white/10">
                      <motion.div
                        className="h-full rounded-full bg-gradient-to-r from-stadia-blue to-stadia-green"
                        animate={{
                          width: `${f.backupProgress ? (f.backupProgress.done / Math.max(f.backupProgress.total, 1)) * 100 : 0}%`,
                        }}
                        transition={{ ease: 'linear', duration: 0.3 }}
                      />
                      <div className="progress-shimmer pointer-events-none absolute inset-0" />
                    </div>
                    {f.backupProgress && (
                      <div className="mt-4 grid grid-cols-3 gap-3 font-mono text-[11.5px] text-mist-500">
                        <div>
                          <div className="text-mist-600">已读</div>
                          {fmtSize(f.backupProgress.done)}
                        </div>
                        <div>
                          <div className="text-mist-600">速度</div>
                          {f.backupProgress.rate_kb} KB/s
                        </div>
                        <div>
                          <div className="text-mist-600">剩余</div>
                          {fmtTime(f.backupProgress.eta_s)}
                        </div>
                      </div>
                    )}
                    <p className="mt-4 text-[12.5px] text-warn">
                      逐字读很慢，保持插线；中途可以取消，未完成的文件会自动删掉。
                    </p>
                  </div>
                )}

                {f.phase === 'confirm_image' && f.pendingImage && (
                  <div className="flex flex-1 flex-col justify-center">
                    <BlurHeading
                      text="确认刷入本地镜像"
                      className="text-[22px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text="已解析镜像结构，确认无误再写入。"
                      className="mt-1.5 text-[13px] text-mist-400"
                    />
                    <div className="mt-5 space-y-0 overflow-hidden rounded-xl border border-white/[.08] bg-white/[.02] text-[12.5px]">
                      {[
                        ['文件', f.pendingImage.name],
                        ['大小', fmtSize(f.pendingImage.size)],
                        ['目标分区', `${f.pendingImage.partition}（slot ${f.pendingImage.slot}）`],
                        ['reset handler', f.pendingImage.reset_handler],
                        ['带 IVT', f.pendingImage.bootable ? '是' : '否'],
                      ].map(([k, v], i) => (
                        <div
                          key={k}
                          className={cn(
                            'flex items-center justify-between gap-4 px-3.5 py-2.5',
                            i > 0 && 'border-t border-white/[.05]',
                          )}
                        >
                          <span className="text-mist-500">{k}</span>
                          <span className="truncate font-mono text-mist-200">{v}</span>
                        </div>
                      ))}
                      <div className="flex items-center justify-between gap-4 border-t border-white/[.05] px-3.5 py-2.5">
                        <span className="text-mist-500">SHA-256</span>
                        <span className="truncate font-mono text-[11px] text-mist-400">
                          {f.pendingImage.sha256.slice(0, 24)}…
                        </span>
                      </div>
                    </div>
                    <p className="mt-3 text-[12px] leading-relaxed text-warn">
                      将写入 {f.pendingImage.partition}。如果这不是你确认过的镜像，先取消。
                    </p>
                  </div>
                )}

                {f.phase === 'flashing' && (
                  <div className="flex flex-1 flex-col justify-center">
                    <div className="mb-1 flex items-end justify-between">
                      <BlurHeading
                        text="正在刷写"
                        className="text-[22px] font-semibold tracking-tight"
                      />
                      <span className="font-mono text-[13px] text-mist-400">{f.progress}%</span>
                    </div>
                    <div className="relative mt-3 h-1.5 overflow-hidden rounded-full bg-white/10">
                      <motion.div
                        className="h-full rounded-full bg-gradient-to-r from-stadia-blue via-stadia-green to-stadia-yellow"
                        animate={{ width: `${f.progress}%` }}
                        transition={{ ease: 'easeOut', duration: 0.4 }}
                      />
                      <div className="progress-shimmer pointer-events-none absolute inset-0" />
                    </div>
                    <p className="mt-4 text-[12.5px] text-warn">
                      刷写过程中不要拔线、不要断电。
                    </p>
                  </div>
                )}

                {f.phase === 'done' && (
                  <div className="flex flex-1 flex-col items-center justify-center text-center">
                    <motion.div
                      initial={{ scale: 0.7, opacity: 0 }}
                      animate={{ scale: 1, opacity: 1 }}
                      transition={{ type: 'spring', stiffness: 260, damping: 18 }}
                      className="mb-5 flex h-16 w-16 items-center justify-center rounded-full border border-ok/30 bg-ok/10 text-2xl text-ok"
                    >
                      ✓
                    </motion.div>
                    <BlurHeading
                      text="刷写完成"
                      center
                      className="text-[24px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text={`设备状态：${doneLabel}。按几次键、推一下摇杆确认有反应。`}
                      center
                      className="mt-2 max-w-sm text-balance text-[13px] text-mist-400"
                    />
                    {(f.doneInfo?.becomes ?? '').includes('045E') && (
                      <p className="mt-3 max-w-md text-[11.5px] leading-relaxed text-mist-600">
                        改过设备名称的话：若设备管理器仍显示旧名字，稍等片刻会自动刷新（拔插手柄也能加快）。
                      </p>
                    )}

                    {f.selfCheck && (
                      <div className="mt-5 w-full max-w-md rounded-xl border border-white/[.07] bg-white/[.025] px-3.5 py-3 text-left">
                        <div className="flex items-center justify-between">
                          <div className="text-[13px] font-medium text-mist-200">刷写后自检</div>
                          <span className={f.selfCheck.ok ? 'text-[12px] text-ok' : 'text-[12px] text-warn'}>
                            {f.selfCheck.ok ? '通过' : '有异常'}
                          </span>
                        </div>
                        <div className="mt-2 space-y-1 text-[11.5px] leading-relaxed text-mist-400">
                          <div>设备：{f.selfCheck.ids.join(', ') || '未识别'}</div>
                          {f.selfCheck.expect && (
                            <div>ID 匹配 {f.selfCheck.expect}：{f.selfCheck.id_match ? '是' : '否'}</div>
                          )}
                          <div>XInput 手柄：{f.selfCheck.xinput} {f.selfCheck.xinput === 1 ? '（正常）' : '（正常应为 1）'}</div>
                          <div>音频端点：{f.selfCheck.audio.length ? f.selfCheck.audio.join('、') : '未检测到'}</div>
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {f.phase === 'driver_check' && (
                  <div className="flex flex-1 flex-col items-center justify-center text-center">
                    <motion.div
                      className="mb-5 h-10 w-10 rounded-full border-2 border-white/10 border-t-stadia-blue"
                      animate={{ rotate: 360 }}
                      transition={{ repeat: Infinity, duration: 0.9, ease: 'linear' }}
                    />
                    <BlurHeading
                      text="驱动检查"
                      center
                      className="text-[22px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text="正在检查 1FC9:0135 的 WinUSB 驱动…"
                      center
                      className="mt-2 max-w-md text-balance text-[13px] leading-relaxed text-mist-400"
                    />
                  </div>
                )}

                {f.phase === 'driver_missing' && (
                  <div className="flex flex-1 flex-col items-center justify-center text-center">
                    <motion.div
                      className="flex flex-col items-center"
                      animate={{ y: zadigOpen ? -28 : 0 }}
                      transition={{ type: 'spring', stiffness: 260, damping: 28 }}
                    >
                      <BlurHeading
                        text="驱动安装"
                        center
                        className="text-[22px] font-semibold tracking-tight"
                      />
                      <BlurCopy
                        text="点「一键装驱动」自动装 WinUSB，弹窗点「是」即可，装完自动检测；失败再展开 Zadig 手动步骤。"
                        center
                        className="mt-2 max-w-2xl text-balance text-[13px] leading-relaxed text-mist-400"
                      />
                      {f.driverInstalling && (
                        <div className="mt-3 flex items-center gap-2 text-[12px] text-stadia-blue">
                          <motion.div
                            className="h-3.5 w-3.5 rounded-full border-2 border-white/10 border-t-stadia-blue"
                            animate={{ rotate: 360 }}
                            transition={{ repeat: Infinity, duration: 0.9, ease: 'linear' }}
                          />
                          {f.driverInstallNote || '正在安装…'}
                        </div>
                      )}
                      {!f.driverInstalling && f.driverInstallNote && (
                        <p className="mt-2 text-[12px] text-mist-300">
                          {f.driverInstallNote}
                        </p>
                      )}
                      <p className="mt-3 text-[12px] leading-relaxed text-mist-500">
                        驱动未就绪时不会自动进入下一步。装好后点「重新检测」，或确认已装再继续。
                      </p>
                      <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
                        <MagButton size="lg" onClick={f.installDriver} disabled={f.driverInstalling}>
                          {f.driverInstalling ? '正在安装…' : '一键装驱动'}
                        </MagButton>
                        <MagButton variant="ghost" size="lg" onClick={f.recheckDriver}>
                          重新检测
                        </MagButton>
                        <MagButton variant="ghost" size="lg" onClick={f.confirmDriverReady}>
                          我确认已装，继续
                        </MagButton>
                      </div>
                    </motion.div>
                    <button
                      type="button"
                      onClick={() => setZadigOpen((v) => !v)}
                      className="mt-3 flex items-center gap-1.5 text-[12px] text-mist-500 transition-colors hover:text-mist-300"
                    >
                      <motion.span
                        animate={{ rotate: zadigOpen ? 90 : 0 }}
                        transition={{ duration: 0.2 }}
                        className="inline-block text-[10px]"
                      >
                        ▶
                      </motion.span>
                      自动安装失败？展开 Zadig 手动步骤
                    </button>
                    <div
                      className={`zadig-reveal w-full max-w-3xl text-left ${zadigOpen ? 'is-open' : ''}`}
                    >
                      <div className="zadig-reveal__inner">
                        <div className="mt-2 grid w-full grid-cols-3 gap-2">
                          <figure className="rounded-xl border border-white/[.08] bg-white/[.02] p-2">
                            <img
                              src={zadigListAll}
                              alt="Zadig Options 菜单勾选 List All Devices"
                              className="w-full rounded-lg border border-white/[.06]"
                            />
                            <figcaption className="mt-1.5 text-[11px] text-mist-500">
                              1. Options → List All Devices
                            </figcaption>
                          </figure>
                          <figure className="rounded-xl border border-white/[.08] bg-white/[.02] p-2">
                            <img
                              src={zadigSelectDevice}
                              alt="Zadig 下拉框选择 FR Blank RT Family"
                              className="w-full rounded-lg border border-white/[.06]"
                            />
                            <figcaption className="mt-1.5 text-[11px] text-mist-500">
                              2. 选 SP / FR Blank RT Family
                            </figcaption>
                          </figure>
                          <figure className="rounded-xl border border-white/[.08] bg-white/[.02] p-2">
                            <img
                              src={zadigReinstall}
                              alt="Zadig 驱动选 WinUSB 并点 Reinstall Driver"
                              className="w-full rounded-lg border border-white/[.06]"
                            />
                            <figcaption className="mt-1.5 text-[11px] text-mist-500">
                              3. WinUSB → Reinstall Driver
                            </figcaption>
                          </figure>
                        </div>
                        <div className="mt-2 flex items-center gap-2">
                          <button
                            type="button"
                            onClick={f.installDriverManual}
                            className="rounded-lg border border-stadia-blue/40 bg-stadia-blue/10 px-3 py-1.5 text-[11.5px] text-mist-100 transition-colors hover:bg-stadia-blue/20"
                          >
                            打开 Zadig（手动）
                          </button>
                          <span className="text-[11px] text-mist-600">
                            选 Interface 0，目标驱动必须 WinUSB
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                {f.phase === 'fuse_check' && (
                  <div className="flex flex-1 flex-col items-center justify-center text-center">
                    <motion.div
                      className="mb-5 h-10 w-10 rounded-full border-2 border-white/10 border-t-stadia-blue"
                      animate={{ rotate: 360 }}
                      transition={{ repeat: Infinity, duration: 0.9, ease: 'linear' }}
                    />
                    <BlurHeading
                      text="芯片熔丝检查"
                      center
                      className="text-[22px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text="读取 SDP 设备产品名，判断 FIELD_RETURN 是否已烧。"
                      center
                      className="mt-2 max-w-md text-balance text-[13px] leading-relaxed text-mist-400"
                    />
                  </div>
                )}

                {f.phase === 'fuse' && (
                  <div className="flex flex-1 flex-col items-center overflow-y-auto py-4 text-center">
                    <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-full border border-danger/30 bg-danger/10 text-xl text-danger">
                      !
                    </div>
                    <BlurHeading
                      text="芯片熔丝"
                      center
                      className="text-[22px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text={
                        f.burningFuse
                          ? '正在永久烧写 FIELD_RETURN 熔丝，设备会短暂断开重连，请勿拔线…'
                          : (f.fuseRequired ?? '')
                      }
                      center
                      className="mt-2 max-w-md text-balance text-[13px] leading-relaxed text-mist-400"
                    />
                    {f.burningFuse && (
                      <motion.div
                        className="mt-4 h-9 w-9 shrink-0 rounded-full border-2 border-white/10 border-t-danger"
                        animate={{ rotate: 360 }}
                        transition={{ repeat: Infinity, duration: 0.9, ease: 'linear' }}
                      />
                    )}
                    <div className="mt-4 max-w-md rounded-xl border border-danger/30 bg-danger/[.06] p-4 text-left text-[12px] leading-relaxed text-mist-300">
                      <p>· 这一步会永久烧掉 FIELD_RETURN eFuse，不可逆。</p>
                      <p>· 烧完后原厂固件仍可刷回，但 eFuse 不能恢复。</p>
                      <p>· 请选择是否现在烧熔丝。</p>
                    </div>
                    <div className="mt-4 grid w-full max-w-md grid-cols-2 gap-2">
                      <button
                        type="button"
                        disabled={f.burningFuse}
                        onClick={() => {
                          setFuseChoice('skip')
                          setFuseAck(false)
                        }}
                        className={`rounded-lg border px-3 py-2 text-[12px] transition-colors ${
                          fuseChoice === 'skip'
                            ? 'border-stadia-blue/50 bg-stadia-blue/10 text-mist-100'
                            : 'border-white/10 text-mist-400 hover:bg-white/[.05]'
                        }`}
                      >
                        暂不熔丝，先备份
                      </button>
                      <button
                        type="button"
                        disabled={f.burningFuse}
                        onClick={() => setFuseChoice('fuse')}
                        className={`rounded-lg border px-3 py-2 text-[12px] transition-colors ${
                          fuseChoice === 'fuse'
                            ? 'border-danger/50 bg-danger/10 text-danger'
                            : 'border-white/10 text-mist-400 hover:bg-white/[.05]'
                        }`}
                      >
                        现在烧熔丝（不可逆）
                      </button>
                    </div>
                    <AnimatePresence initial={false}>
                      {fuseChoice === 'fuse' && !f.burningFuse && (
                        <motion.label
                          initial={{ opacity: 0, height: 0, y: -6 }}
                          animate={{ opacity: 1, height: 22, y: 0 }}
                          exit={{ opacity: 0, height: 0, y: -6 }}
                          transition={{ duration: 0.22, ease: 'easeOut' }}
                          className="mt-3 flex items-center gap-2 overflow-hidden text-[12px] text-mist-400"
                        >
                          <input
                            type="checkbox"
                            checked={fuseAck}
                            onChange={(e) => setFuseAck(e.target.checked)}
                            className="h-3.5 w-3.5 accent-danger"
                          />
                          我已了解 FIELD_RETURN 熔丝不可恢复
                        </motion.label>
                      )}
                    </AnimatePresence>
                    <div className="mt-4 flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setFuseChoice('skip')
                          setFuseAck(false)
                          f.reset()
                        }}
                        className="rounded-lg border border-white/10 px-4 py-2 text-[12px] text-mist-400 transition-colors hover:bg-white/[.05]"
                      >
                        取消
                      </button>
                      <button
                        type="button"
                        disabled={f.burningFuse || (fuseChoice === 'fuse' && !fuseAck)}
                        onClick={() => {
                          if (f.burningFuse) return
                          if (fuseChoice === 'fuse' && !fuseAck) return
                          setFuseAck(false)
                          if (fuseChoice === 'skip') f.skipFuse()
                          else f.burnFuse()
                        }}
                        className={`rounded-lg border px-4 py-2 text-[12px] transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                          fuseChoice === 'fuse'
                            ? 'border-danger/40 bg-danger/15 text-danger hover:bg-danger/25'
                            : 'border-stadia-blue/40 bg-stadia-blue/10 text-mist-100 hover:bg-stadia-blue/20'
                        }`}
                      >
                        {f.burningFuse ? '正在烧熔丝…' : '确认选择'}
                      </button>
                    </div>
                  </div>
                )}

                {f.phase === 'error' && (
                  <div className="flex flex-1 flex-col items-center justify-center text-center">
                    <div className="mb-5 flex h-16 w-16 items-center justify-center rounded-full border border-danger/30 bg-danger/10 text-2xl text-danger">
                      !
                    </div>
                    <BlurHeading
                      text="操作中断"
                      center
                      className="text-[22px] font-semibold tracking-tight"
                    />
                    <BlurCopy
                      text={f.error ?? ''}
                      center
                      className="mt-2 max-w-md text-balance text-[13px] leading-relaxed text-mist-400"
                    />
                    <p className="mt-2 text-[12px] text-mist-500">
                      手柄不会变砖：原厂固件仍在 App B，可重新进 SDP 再刷。
                    </p>
                    {f.logs.some((line) => line.includes('Access denied')) && (
                      <p className="mt-1 text-[12px] text-warn">
                        USB 设备没权限：请点底部「一键装驱动」，给 1FC9:0135 装 WinUSB。
                      </p>
                    )}
                    {f.driverState === 'launched' && (
                      <div className="mt-3 w-full max-w-md rounded-xl border border-stadia-blue/25 bg-stadia-blue/[.06] p-3 text-left">
                        <div className="text-[12.5px] text-mist-200">
                          Zadig 里完成这三步，然后回来点「我装好了，重新检测」
                        </div>
                        <ol className="mt-2 space-y-1.5">
                          {f.driverSteps.map((s, i) => (
                            <li key={i} className="flex gap-2 text-[11.5px] leading-relaxed text-mist-400">
                              <span className="font-mono text-mist-600">{i + 1}.</span>
                              <span>{s}</span>
                            </li>
                          ))}
                        </ol>
                        <div className="mt-2.5">
                          <MagButton variant="ghost" onClick={f.recheckDriver}>
                            我装好了，重新检测
                          </MagButton>
                          <MagButton variant="ghost" onClick={f.confirmDriverReady}>
                            我确认已装 WinUSB，继续
                          </MagButton>
                        </div>
                      </div>
                    )}
                    {f.driverState === 'ok' && (
                      <div className="mt-3 flex items-center gap-2 text-[12px] text-ok">
                        <span>✓</span> 驱动已就绪，点「重新开始」再刷一次
                      </div>
                    )}
                    {f.driverInstalling && (
                      <p className="mt-2 text-[12px] text-stadia-blue">
                        {f.driverInstallNote || '正在静默安装 WinUSB 驱动…'}
                      </p>
                    )}
                  </div>
                )}
                  </>
                )}
              </motion.div>
            </AnimatePresence>
          </div>

          <footer className="flex h-[68px] shrink-0 items-center justify-between border-t border-white/[.06] px-6">
            <div className="font-mono text-[11px] text-mist-600">
              {f.phase === 'idle' && (f.probe?.state === 'none' ? 'Device not found' : 'Ready')}
              {f.phase === 'sdp' && 'Waiting for SDP…'}
              {f.phase === 'firmware' && `Selected: #${selected}`}
              {f.phase === 'flashing' && 'Do not unplug…'}
              {f.phase === 'backup' && 'Reading flash…'}
              {f.phase === 'confirm_image' && 'Confirm before writing'}
              {f.phase === 'done' && 'All good'}
              {f.phase === 'error' && 'Aborted'}
            </div>
            {toolPage === 'none' && (
            <div className="flex gap-2">
              {f.phase === 'idle' && (
                <MagButton size="lg" onClick={f.start}>
                  开始检测
                </MagButton>
              )}
              {f.phase === 'sdp' && (
                <MagButton variant="ghost" size="lg" onClick={f.reset}>
                  重新开始
                </MagButton>
              )}
              {f.phase === 'firmware' && (
                <>
                  <MagButton variant="ghost" size="lg" onClick={f.reset}>
                    返回
                  </MagButton>
                  <MagButton size="lg" onClick={() => f.flash(selected)}>
                    开始刷写
                  </MagButton>
                </>
              )}
              {f.phase === 'backup' && (
                <MagButton variant="danger" size="lg" onClick={f.cancelTask}>
                  取消备份
                </MagButton>
              )}
              {f.phase === 'confirm_image' && f.pendingImage && (
                <>
                  <MagButton variant="ghost" size="lg" onClick={f.dismissImage}>
                    取消
                  </MagButton>
                  <MagButton
                    variant="danger"
                    size="lg"
                    onClick={() => f.flashImage(f.pendingImage!.path)}
                  >
                    确认刷入 {f.pendingImage.partition}
                  </MagButton>
                </>
              )}
              {(f.phase === 'done' || f.phase === 'error') && (
                <>
                  {f.phase === 'error' && (
                    <MagButton size="lg" onClick={f.installDriver} disabled={f.driverInstalling}>
                      {f.driverInstalling ? '正在安装…' : '一键装驱动'}
                    </MagButton>
                  )}
                  <MagButton
                    variant="ghost"
                    size="lg"
                    onClick={() => {
                      if (f.phase === 'done') f.clearFuseBurned()
                      f.reset()
                    }}
                  >
                    {f.phase === 'done' ? '再刷一台' : '重新开始'}
                  </MagButton>
                </>
              )}
            </div>
            )}
          </footer>
        </section>
      </main>
      </div>
      {new URLSearchParams(window.location.search).has('preview') && <PreviewSwitcher />}
    </div>
  )
}
