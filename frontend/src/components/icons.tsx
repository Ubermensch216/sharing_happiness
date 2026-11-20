import type { CSSProperties } from 'react'
import {
  Utensils, House, Wallet, ShoppingBasket, Stethoscope, Shapes, CircleHelp,
  BookOpen, HeartHandshake, Gift, Car, Shirt, Wrench, Briefcase, Package, Baby,
  Clock as ClockIcon, ShieldCheck, Scale, MapPin, Target,
  type LucideIcon,
} from 'lucide-react'
import { useCodes } from '../lib/useCodes'
import type { Chip } from '../types'

export {
  Sparkles, TriangleAlert, Lock, Check, X, Undo2, Redo2, Moon, Sun, CircleCheck, CircleDashed, Search, Leaf,
  ClipboardPen, ScanSearch, ChartColumn, FolderCog, Settings, ClipboardList, ClipboardCheck, Hourglass, Package, Users, Truck,
  Trash2, Camera, Bot, PartyPopper, User, UserPlus, UserCheck, ArrowLeft, ArrowRight, RotateCcw, Phone, History, Zap,
  LayoutDashboard, Info, Columns3, CalendarClock, Minus, Plus, Download, Printer, Circle, FileText, Clock,
  Pencil, SlidersHorizontal, Database, Server, MapPin, ShieldCheck, ChevronUp, ChevronDown, ArrowUpDown,
} from 'lucide-react'
export type { LucideIcon }

/** 이모지 대신 쓰는 플랫(선형) 아이콘. 크기는 글자에 맞추고, 스크린리더에는 숨긴다(의미는 옆 텍스트가 전달). */
export function Icon({ as: C, size = 16, className = '', style }: { as: LucideIcon; size?: number; className?: string; style?: CSSProperties }) {
  return <C size={size} strokeWidth={2} aria-hidden="true" focusable="false" style={style}
    className={`inline-block shrink-0 align-[-0.18em] ${className}`} />
}

/** 자원·요청 유형별 아이콘 (색은 호출하는 쪽의 currentColor 를 따른다) */
export const TYPE_ICON: Record<string, LucideIcon> = {
  MF: Utensils, HS: House, CS: Wallet, ES: ShoppingBasket, MD: Stethoscope, OS: Shapes,
}
export const TYPE_ICON_BY_NAME: Record<string, LucideIcon> = {
  utensils: Utensils, house: House, wallet: Wallet, 'shopping-basket': ShoppingBasket,
  stethoscope: Stethoscope, shapes: Shapes, 'book-open': BookOpen, 'heart-handshake': HeartHandshake,
  gift: Gift, car: Car, shirt: Shirt, wrench: Wrench, briefcase: Briefcase, package: Package, baby: Baby,
}
export const TYPE_ICON_CHOICES: { key: string; label: string }[] = [
  { key: 'utensils', label: '식품' }, { key: 'house', label: '주거' }, { key: 'wallet', label: '현금' },
  { key: 'shopping-basket', label: '생필품' }, { key: 'stethoscope', label: '의료' }, { key: 'book-open', label: '교육' },
  { key: 'heart-handshake', label: '돌봄' }, { key: 'gift', label: '후원' }, { key: 'car', label: '교통' },
  { key: 'shirt', label: '의류' }, { key: 'wrench', label: '수리' }, { key: 'briefcase', label: '일자리' },
  { key: 'package', label: '물품' }, { key: 'baby', label: '아동' }, { key: 'shapes', label: '기타' },
]
export function TypeIcon({ type, icon, size = 16, className }: { type: string; icon?: string; size?: number; className?: string }) {
  const codes = useCodes()
  const iconKey = icon ?? codes?.types.find(t => t.code === type)?.icon
  const Comp = (iconKey && TYPE_ICON_BY_NAME[iconKey]) || TYPE_ICON[type] || CircleHelp
  return <Icon as={Comp} size={size} className={className} />
}

/** 점수 요소(설명 칩) 아이콘 */
const FACTOR_ICON: Record<string, LucideIcon> = {
  need: Target, urgency: ClockIcon, vulnerability: ShieldCheck, fairness: Scale, proximity: MapPin,
}

/** 예전에 저장된 칩 라벨 앞의 이모지(🏷 ⏰ 등)를 떼어낸다 */
export const stripEmoji = (s: string) => s.replace(/^[\p{Extended_Pictographic}️‍\s]+/u, '')

export function ChipView({ c, style }: { c: Chip; style?: CSSProperties }) {
  return <span className="chip" style={style}><Icon as={FACTOR_ICON[c.key] ?? Target} size={13} />{stripEmoji(c.label)}</span>
}
