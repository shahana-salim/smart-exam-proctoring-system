import { useState } from 'react'
import { displayMarks, marksHint, validMarks } from './marks'

export default function MarksInput({ label, name, initial }) {
  const [value, setValue] = useState(initial == null ? '' : displayMarks(initial))
  const invalid = value !== '' && !validMarks(value)
  return <div>
    <label>{label}
      <input type="text" inputMode="decimal" name={name} required value={value}
        aria-describedby={name + '-hint'} aria-invalid={invalid}
        onChange={event => setValue(event.target.value)} />
    </label>
    <small id={name + '-hint'} className={invalid ? 'invalid-mark' : undefined}>
      {invalid && 'Correction needed. '}{marksHint}
    </small>
  </div>
}
