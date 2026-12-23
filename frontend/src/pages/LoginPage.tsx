import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Eye, EyeOff } from 'lucide-react'
import { useState } from 'react'
import { PaperScene } from '../components/PaperScene'
import { Notice } from '../components/ui'
import { api, errorText, type User } from '../lib/api'

export function LoginPage() {
  const client = useQueryClient()
  const [creating, setCreating] = useState(false)
  const [readable, setReadable] = useState(false)
  const { data: config } = useQuery({ queryKey: ['auth-config'], queryFn: () => api<{ signup_allowed: boolean }>('auth/config') })
  const submit = useMutation({
    mutationFn: (form: FormData) => api<User>(creating ? 'auth/signup' : 'auth/login', { json: Object.fromEntries(form) }),
    onSuccess: (user) => {
      client.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' }) // nothing cached for another account
      client.setQueryData(['me'], user)
    },
  })

  return (
    <main className="login" onPointerMove={(e) => {
      if (e.pointerType !== 'mouse') return
      e.currentTarget.style.setProperty('--px', String(e.clientX / innerWidth - 0.5))
      e.currentTarget.style.setProperty('--py', String(e.clientY / innerHeight - 0.5))
    }}>
      <section className="login-intro">
        <PaperScene />
        <div className="login-words">
          <h1>ARA</h1>
          <p className="login-name">Academic Research Assistant</p>
          <p>Upload your papers, ask about them by text or voice, and check every answer <mark>on the page it came from.</mark></p>
        </div>
      </section>
      <section className="login-account">
        <form onSubmit={(e) => { e.preventDefault(); submit.mutate(new FormData(e.currentTarget)) }}>
          <h2>{creating ? 'Create an account' : 'Sign in'}</h2>
          <label>Email<input name="email" type="email" autoComplete="email" required autoFocus /></label>
          <label>
            <span className="login-password">Password{creating && <span className="detail">At least 8 characters</span>}</span>
            <input name="password" type={readable ? 'text' : 'password'} required minLength={creating ? 8 : 1} maxLength={200} autoComplete={creating ? 'new-password' : 'current-password'} />
          </label>
          <button type="button" className="button quiet reveal" aria-pressed={readable} onClick={() => setReadable(!readable)}>
            {readable ? <EyeOff size={16} aria-hidden /> : <Eye size={16} aria-hidden />} {readable ? 'Hide what I type' : 'Show what I type'}
          </button>
          {submit.isError && <Notice tone="error">{errorText(submit.error)}</Notice>}
          <button type="submit" className="button primary" disabled={submit.isPending}>{creating ? 'Create account' : 'Sign in'}</button>
          {(creating || config?.signup_allowed) && (
            <p className="login-switch">
              {creating ? 'Already have an account?' : 'New to ARA?'}
              <button type="button" className="text-button" onClick={() => { setCreating(!creating); submit.reset() }}>
                {creating ? 'Sign in' : 'Create an account'}
              </button>
            </p>
          )}
        </form>
      </section>
    </main>
  )
}
