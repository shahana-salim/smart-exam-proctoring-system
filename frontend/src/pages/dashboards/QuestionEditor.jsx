import { useState } from 'react'
import MarksInput from './MarksInput'
import { marksHint, validMarks } from './marks'
import { kinds, levels } from './questionTypes'

export default function QuestionEditor({ bank, review, item, onSave, onCancel, busy, error }) {
  const [kind, setKind] = useState(item.kind || 'SINGLE')
  const [choices, setChoices] = useState(item.kind === 'TRUE_FALSE' ? ['', ''] : item.options || ['', ''])
  const [answers, setAnswers] = useState(item.correct_answers || [])
  const [warning, setWarning] = useState('')
  const binary = kind === 'TRUE_FALSE'
  const multiple = kind === 'MULTIPLE'
  const options = binary ? ['True', 'False'] : choices

  function remove(index) {
    setChoices(choices.filter((_, i) => i !== index))
    setAnswers(answers.filter(i => i !== index).map(i => i > index ? i - 1 : i))
  }

  function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    if (!validMarks(data.marks)) return setWarning(marksHint)
    if (!data.text.trim()) return setWarning('Enter a question.')
    const trimmed = options.map(option => option.trim())
    if (trimmed.includes('')) return setWarning('Enter text for every option.')
    if (new Set(trimmed.map(value => value.toLowerCase())).size !== trimmed.length) {
      return setWarning('Each option must be distinct.')
    }
    if (multiple ? answers.length < 2 : answers.length !== 1) {
      return setWarning(multiple ? 'Select at least two correct answers.' : 'Select one correct answer.')
    }
    setWarning('')
    onSave({ ...data, kind, options: trimmed, correct_answers: answers })
  }

  return <form onSubmit={submit}>
    <h2>{item.id ? 'Edit question' : 'New question'}</h2>
    <fieldset disabled={busy}>
      <legend>Question details</legend>
      {review && <label>Topic<input required name="topic" maxLength={160} defaultValue={item.topic} /></label>}
      {bank && <div className="draft-grid">
        <label>Subject<input required name="subject" maxLength={160} defaultValue={item.subject} /></label>
        <label>Topic<input required name="topic" maxLength={160} defaultValue={item.topic} /></label>
      </div>}
      <div className="draft-grid">
        <label>Question type
          <select value={kind} onChange={event => {
            setKind(event.target.value)
            setAnswers([])
            setWarning('')
          }}>
            {Object.entries(kinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label>Difficulty
          <select name="difficulty" defaultValue={item.difficulty || 'MEDIUM'}>
            {Object.entries(levels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
      </div>
      <label>Question text<textarea name="text" required rows={3} maxLength={5000} defaultValue={item.text} /></label>
      <MarksInput label="Marks" name="marks" initial={item.marks ?? 1} />
    </fieldset>
    <fieldset disabled={busy}>
      <legend>Options and correct answers</legend>
      <p>{multiple ? 'Check at least two correct options.' : 'Select the correct option.'}</p>
      {options.map((option, i) => <div className="choice" key={i}>
        <input type={multiple ? 'checkbox' : 'radio'} aria-label={'Correct option ' + (i + 1)}
          checked={answers.includes(i)} onChange={event => setAnswers(!multiple ? [i] :
            event.target.checked ? [...answers, i] : answers.filter(value => value !== i))} />
        {binary ? <span>{option}</span> :
          <input type="text" required maxLength={1000} value={option} placeholder={'Option ' + (i + 1)}
            aria-label={'Option ' + (i + 1)}
            onChange={event => setChoices(choices.map((value, j) => j === i ? event.target.value : value))} />}
        {!binary && choices.length > 2 && <button type="button" aria-label={'Remove option ' + (i + 1)}
          onClick={() => remove(i)}>&times;</button>}
      </div>)}
      {!binary && <button type="button" onClick={() => setChoices([...choices, ''])}>Add option</button>}
      <label>Answer explanation {review ? '' : '(optional)'}
        <textarea required={review} name="explanation" rows={2} maxLength={5000} defaultValue={item.explanation} />
      </label>
    </fieldset>
    {(warning || error) && <p role="alert">{warning || error}</p>}
    <div className="draft-bar">
      <button className="save" disabled={busy}>Save question</button>
      <button type="button" disabled={busy} onClick={onCancel}>Cancel</button>
    </div>
  </form>
}
