const base = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api/'

export function logout() {
  localStorage.removeItem('access')
  localStorage.removeItem('refresh')
}

function messages(value) {
  return value && typeof value === 'object' ? Object.values(value).flatMap(messages) : [value]
}

export async function api(path, { method = 'GET', data, publicRequest = false, signal } = {}) {
  const headers = {}
  const multipart = data instanceof FormData
  if (data && !multipart) headers['Content-Type'] = 'application/json'
  if (!publicRequest) headers.Authorization = 'Bearer ' + localStorage.getItem('access')
  const send = () => fetch(base + path, {
    method, headers, signal, body: multipart ? data : data && JSON.stringify(data),
  })
  let response = await send()
  const refresh = localStorage.getItem('refresh')
  if (!publicRequest && response.status === 401 && refresh) {
    const tokens = await api('auth/token/refresh/', {
      method: 'POST', publicRequest: true, data: { refresh }, signal,
    })
    if (refresh !== localStorage.getItem('refresh')) throw new Error('Session changed.')
    localStorage.setItem('access', tokens.access)
    headers.Authorization = 'Bearer ' + tokens.access
    response = await send()
  }
  const result = await response.json().catch(() => null)
  if (!response.ok) {
    const error = new Error(result ? messages(result).join(' ') : 'Request failed. Please retry.')
    error.status = response.status
    throw error
  }
  return result
}
