export const marksHint = 'Use positive whole or half marks, such as 1, 1.5 or 2.'

export function validMarks(value) {
  return /^(?:\d{1,6}(?:\.[05]0?)?|\.50?)$/.test(value) && Number(value) > 0
}

// Strip only trailing fractional zeros. Keep legacy hundredths exactly as stored.
export function displayMarks(value) {
  const [whole, fraction = ''] = String(value).split('.')
  const digits = fraction.replace(/0+$/, '')
  return digits ? whole + '.' + digits : whole
}
