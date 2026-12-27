import '@fontsource-variable/source-sans-3'
import '@fontsource-variable/source-sans-3/wght-italic.css'
import '@fontsource-variable/source-serif-4/opsz.css'
import './app.css'
import { QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { Shell } from './components/Shell'
import { Notice } from './components/ui'
import { ApiError, errorText } from './lib/api'
import { useMe } from './lib/queries'
import { WorkspaceProvider } from './lib/workspace'
import { ChatPage } from './pages/ChatPage'
import { GraphPage } from './pages/GraphPage'
import { LoginPage } from './pages/LoginPage'
import { NotesPage } from './pages/NotesPage'
import { PapersPage } from './pages/PapersPage'
import { UsagePage } from './pages/UsagePage'

const signedOut = (error: unknown) => error instanceof ApiError && error.status === 401

const client: QueryClient = new QueryClient({
  queryCache: new QueryCache({
    // A session that ends while the app is open leads back to the sign-in form. The note draft is kept.
    onError: (error, query) => {
      if (signedOut(error) && query.queryKey[0] !== 'me') client.invalidateQueries({ queryKey: ['me'] })
    },
  }),
  defaultOptions: { queries: { staleTime: 5_000, retry: (n, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && n < 2 } },
})

function App() {
  const me = useMe()
  if (me.isPending) return null
  if (signedOut(me.error)) return <LoginPage />
  if (!me.data) {
    return <Notice tone="error" action={<button className="button" onClick={() => me.refetch()}>Try again</button>}>{errorText(me.error)}</Notice>
  }
  return (
    <WorkspaceProvider key={me.data.id} userId={me.data.id}>
      <Routes>
        <Route element={<Shell />}>
          <Route path="/chat" element={<ChatPage key="new" />} />
          <Route path="/chat/:id" element={<ChatPage />} />
          <Route path="/papers" element={<PapersPage />} />
          <Route path="/notes" element={<NotesPage />} />
          <Route path="/notes/:id" element={<NotesPage />} />
          <Route path="/graph/:view?" element={<GraphPage />} />
          <Route path="/usage" element={<UsagePage />} />
          <Route path="*" element={<Navigate to="/chat" replace />} />
        </Route>
      </Routes>
    </WorkspaceProvider>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
