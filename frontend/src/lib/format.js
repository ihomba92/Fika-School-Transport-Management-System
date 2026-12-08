import i18n from 'i18next'
import { TIME_ZONE, atNairobiTime, toDateKey, addDays } from './dates'

// "Jane Wanjiru Mwangi" → "Jane". Used for friendly greetings.
export function firstName(fullName) {
  return fullName.trim().split(/\s+/)[0]
}

// "Jane Mwangi" → "JM". Used in avatars.
export function initials(fullName) {
  const parts = fullName.trim().split(/\s+/)
  const letters = parts.length > 1 ? [parts[0], parts.at(-1)] : parts
  return letters.map((part) => part[0].toUpperCase()).join('')
}

const numberFormat = new Intl.NumberFormat('en-KE')

// 2500 → "KES 2,500"
export function formatKes(amount) {
  return `KES ${numberFormat.format(amount)}`
}

// 2348750 → "KES 2.35M"; under a million it is written out: "KES 108,500".
export function formatKesCompact(amount) {
  if (amount < 1_000_000) return formatKes(amount)
  return `KES ${(amount / 1_000_000).toFixed(2).replace(/\.?0+$/, '')}M`
}

// 2500 → "2,500"
export function formatAmount(amount) {
  return numberFormat.format(amount)
}

// Month and day names are written out rather than left to Intl, because
// browsers disagree on short forms ("Sep" or "Sept"). English or Kiswahili,
// whichever the person chose (src/i18n).
const NAMES = {
  en: {
    months: [
      'Jan',
      'Feb',
      'Mar',
      'Apr',
      'May',
      'Jun',
      'Jul',
      'Aug',
      'Sep',
      'Oct',
      'Nov',
      'Dec',
    ],
    weekdays: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'],
    today: 'Today',
    yesterday: 'Yesterday',
    greetings: ['Good morning', 'Good afternoon', 'Good evening'],
  },
  sw: {
    months: [
      'Jan',
      'Feb',
      'Mac',
      'Apr',
      'Mei',
      'Jun',
      'Jul',
      'Ago',
      'Sep',
      'Okt',
      'Nov',
      'Des',
    ],
    weekdays: [
      'Jumapili',
      'Jumatatu',
      'Jumanne',
      'Jumatano',
      'Alhamisi',
      'Ijumaa',
      'Jumamosi',
    ],
    today: 'Leo',
    yesterday: 'Jana',
    greetings: ['Habari za asubuhi', 'Habari za mchana', 'Habari za jioni'],
  },
}
const names = () => NAMES[i18n.language === 'sw' ? 'sw' : 'en']

// '2026-10-01' → "1 Oct"
export function formatDayMonth(dateKey) {
  const [, month, day] = dateKey.split('-').map(Number)
  return `${day} ${names().months[month - 1]}`
}

const timeFormat = new Intl.DateTimeFormat('en-GB', {
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
  timeZone: TIME_ZONE,
})

// A Date → "06:55"
export function formatTime(date) {
  return timeFormat.format(date)
}

// '2026-10-13' → "Tue" (the admin schedule; stays English)
const WEEKDAYS = NAMES.en.weekdays
export function formatWeekday(dateKey) {
  return WEEKDAYS[atNairobiTime(dateKey, '12:00').getUTCDay()]
}

// A Date → "Tue 13 Oct 2026" ("Jumanne 13 Okt 2026"), in Nairobi.
export function formatLongDate(date) {
  const dateKey = toDateKey(date)
  const weekday = names().weekdays[atNairobiTime(dateKey, '12:00').getUTCDay()]
  return `${weekday} ${formatDayMonth(dateKey)} ${dateKey.slice(0, 4)}`
}

// '+254711204551' → "0711 204 551", the way Kenyans read a number.
export function formatPhone(phone) {
  return `0${formatLocalPhone(phone)}`
}

// '+254722118340' → "722 118 340", for showing a saved number in a form.
export function formatLocalPhone(phone) {
  return phone
    .replace(/^\+254/, '')
    .replace(/(\d{3})(\d{3})(\d{3})/, '$1 $2 $3')
}

// "Today · 06:15", "Yesterday · 08:30" or "2 Oct · 09:00"
export function formatWhen(date, now) {
  const dayKey = toDateKey(date)
  const todayKey = toDateKey(now)
  let day = formatDayMonth(dayKey)
  if (dayKey === todayKey) day = names().today
  else if (dayKey === addDays(todayKey, -1)) day = names().yesterday
  return `${day} · ${formatTime(date)}`
}

// "Good morning", "Good afternoon" or "Good evening", by Nairobi time.
export function greeting(now) {
  const hour = Number(formatTime(now).slice(0, 2))
  const [morning, afternoon, evening] = names().greetings
  if (hour < 12) return morning
  if (hour < 17) return afternoon
  return evening
}

// "1 student", "4 students". English only (admin screens); the parent and
// driver screens use t() with plurals.
export function plural(count, word) {
  if (count === 1) return `${count} ${word}`
  // "stretch" → "stretches", as the server writes it.
  const ending = /(s|sh|ch|x)$/.test(word) ? 'es' : 's'
  return `${count} ${word}${ending}`
}
