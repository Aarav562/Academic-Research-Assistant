import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Notice } from '../components/ui'
import { api, errorText, type User } from '../lib/api'

export function LoginPage() {
  const client = useQueryClient()
  const [creating, setCreating] = useState(false)
  const { data: config } = useQuery({ queryKey: ['auth-config'], queryFn: () => api<{ signup_allowed: boolean }>('auth/config') })
  const submit = useMutation({
    mutationFn: (form: FormData) => api<User>(creating ? 'auth/signup' : 'auth/login', { json: Object.fromEntries(form) }),
    onSuccess: (user) => {
      client.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' }) // nothing cached for another account
      client.setQueryData(['me'], user)
    },
  })

  return (
    <main className="login">
      <form onSubmit={(e) => { e.preventDefault(); submit.mutate(new FormData(e.currentTarget)) }}>
        <h1>{creating ? 'Create an account' : 'Sign in to ARA'}</h1>
        <label>Email<input name="email" type="email" autoComplete="email" required autoFocus /></label>
        <label>
          Password
          <input name="password" type="password" required minLength={creating ? 8 : 1} maxLength={200} autoComplete={creating ? 'new-password' : 'current-password'} aria-describedby={creating ? 'password-rule' : undefined} />
          {creating && <span id="password-rule" className="detail">At least 8 characters</span>}
        </label>
        {submit.isError && <Notice tone="error">{errorText(submit.error)}</Notice>}
        <button type="submit" className="button primary" disabled={submit.isPending}>{creating ? 'Create account' : 'Sign in'}</button>
        {(creating || config?.signup_allowed) && (
          <button type="button" className="button quiet" onClick={() => { setCreating(!creating); submit.reset() }}>
            {creating ? 'I already have an account' : 'Create an account'}
          </button>
        )}
      </form>
    </main>
  )
}
