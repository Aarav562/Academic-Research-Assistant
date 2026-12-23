import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test, type Page } from '@playwright/test'

const paper = (name: string) => fileURLToPath(new URL(`../../eval/papers/${name}`, import.meta.url))
const COLBERT = paper('ColBERT_2020.pdf')
const LORA = paper('LoRA_2021.pdf')
const MODEL = { timeout: 5 * 60_000 } // for anything that waits for a model

test.skip(!existsSync(COLBERT) || !existsSync(LORA), 'Download the papers first: python -m eval.download_papers')

const signUp = async (page: Page) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(`e2e-${crypto.randomUUID()}@example.com`)
  await page.getByLabel('Password').fill('correct horse battery')
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByRole('textbox', { name: 'Question' }).waitFor()
}

const open = (page: Page, name: string) => page.getByRole('navigation', { name: 'Workspace' }).getByRole('link', { name, exact: true }).click()

const ask = async (page: Page, question: string) => {
  await page.getByRole('textbox', { name: 'Question' }).fill(question)
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.locator('.reply.waiting')).toBeVisible()
  await expect(page.locator('.reply.waiting')).toHaveCount(0, MODEL)
}

/** The PDF shows the page that the citation names, with the cited lines marked. */
const expectCitedPage = async (page: Page, citation: string | null) => {
  const cited = citation!.match(/page (\d+)/)![1]
  await expect(page.locator('.pdf-tools')).toContainText(`Page ${cited} of`)
  await expect(page.locator(`[data-page="${cited}"] .pdf-mark`).first()).toBeInViewport()
}

/** A file that opens as a PDF but has nothing to read, like a scan. */
const scan = {
  name: 'scan.pdf',
  mimeType: 'application/pdf',
  buffer: Buffer.from(`%PDF-1.4
1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj
2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]>>endobj
trailer<</Root 1 0 R>>
%%EOF`),
}

test('from two papers to a research approach with evidence', async ({ page, browser }) => {
  await signUp(page)

  await test.step('upload two papers and wait for indexing', async () => {
    await page.getByLabel('PDF files').first().setInputFiles([COLBERT, LORA])
    const rows = page.getByRole('list', { name: 'Added papers' }).getByRole('listitem')
    await expect(rows.getByText('Ready', { exact: true })).toHaveCount(2, MODEL)
  })

  await test.step('ask a question and open the cited page', async () => {
    await ask(page, 'How does ColBERT make ranking with BERT cheaper?')
    const chip = page.locator('.reply .cite').first()
    await chip.click()
    await expectCitedPage(page, await chip.getAttribute('aria-label'))
  })

  await test.step('save two notes while chatting', async () => {
    await page.getByRole('button', { name: 'Add this source to a note' }).click()
    await page.getByRole('textbox', { name: 'Title' }).fill('ColBERT late interaction')
    await page.getByRole('textbox', { name: 'Note' }).fill('ColBERT encodes query and document separately and only compares their token vectors at the end, which keeps ranking fast.')
    await page.getByRole('button', { name: 'Save note' }).click()
    await expect(page.getByText('Saved.')).toBeVisible()
    await page.getByRole('textbox', { name: 'Title' }).fill('Cost of BERT rankers')
    await page.getByRole('textbox', { name: 'Note' }).fill('Rankers built on BERT push every query-document pair through the whole network. That costs orders of magnitude more compute.')
    await page.getByRole('button', { name: 'Attach the latest answer' }).click()
    await page.getByRole('button', { name: 'Save note' }).click()
    await expect(page.getByText('Saved.')).toBeVisible()
  })

  await test.step('everything is there after a reload', async () => {
    await page.reload()
    await expect(page.getByRole('heading', { name: 'How does ColBERT make ranking with BERT cheaper?', level: 2 })).toBeVisible()
    await expect(page.locator('.reply .cite').first()).toBeVisible()
    await open(page, 'Notes')
    await expect(page.getByText('ColBERT late interaction')).toBeVisible()
    await expect(page.getByText('Cost of BERT rankers')).toBeVisible()
  })

  await test.step('connect the notes', async () => {
    await open(page, 'Graph')
    await page.getByRole('button', { name: 'List', exact: true }).click()
    await page.getByRole('button', { name: 'Set up connections' }).click()
    await expect(page.getByText('1 link added.')).toBeVisible(MODEL)
    await page.locator('.connection').click()
    await expect(page.getByText('Linked automatically')).toBeVisible()
    await page.reload()
    await expect(page.locator('.connection')).toHaveCount(1)
  })

  await test.step('get an approach and open its evidence', async () => {
    await page.getByRole('checkbox', { name: /ColBERT late interaction/ }).check()
    await page.getByRole('checkbox', { name: /Cost of BERT rankers/ }).check()
    await page.getByRole('button', { name: 'Explore research approaches' }).click()
    await expect(page.locator('.approach').first()).toBeVisible(MODEL)
    const chip = page.locator('.approach .cite').first()
    await chip.click()
    await expectCitedPage(page, await chip.getAttribute('aria-label'))
  })

  await test.step('another user sees none of it', async () => {
    await page.getByRole('button', { name: 'Close' }).click() // the list of chats is hidden beside a PDF
    await open(page, 'Chat')
    await page.getByRole('region', { name: 'Chats' }).getByRole('link', { name: /How does ColBERT/ }).click()
    await page.waitForURL(/\/chat\/.+/)
    const other = await (await browser.newContext()).newPage()
    await signUp(other)
    await expect(other.getByRole('region', { name: 'Chats' }).getByRole('link', { name: /ColBERT/ })).toHaveCount(0)
    await open(other, 'Papers')
    await expect(other.getByText('No papers yet.')).toBeVisible()
    await open(other, 'Notes')
    await expect(other.getByText('No notes yet')).toBeVisible()
    await other.goto(page.url())
    await expect(other.getByText('Chat not found.')).toBeVisible()
  })
})

test('a question the papers do not answer gets no citation', async ({ page }) => {
  await signUp(page)
  await page.getByLabel('PDF files').first().setInputFiles([LORA])
  await expect(page.getByRole('list', { name: 'Added papers' }).getByText('Ready', { exact: true })).toBeVisible(MODEL)
  await ask(page, 'According to the LoRA paper, how many GPU hours were needed to pretrain Llama 2 70B?')
  await expect(page.getByText('No answer found in this paper.')).toBeVisible()
  await expect(page.locator('.reply .cite')).toHaveCount(0)
})

test('a paper without text fails with a reason and can be retried', async ({ page }) => {
  await signUp(page)
  await open(page, 'Papers')
  await page.getByLabel('PDF files').setInputFiles([scan, { name: 'letter.pdf', mimeType: 'application/pdf', buffer: Buffer.from('not a pdf') }])
  await expect(page.getByText(/letter\.pdf: /)).toBeVisible() // refused right away, never stored
  const row = page.locator('.papers > li')
  await expect(row.getByText('Failed', { exact: true })).toBeVisible(MODEL)
  await expect(row.locator('.error-text')).not.toBeEmpty()
  await row.getByRole('button', { name: 'Try again' }).click()
  await expect(row.getByText('Failed', { exact: true })).toBeVisible(MODEL)
  await expect(row).toHaveCount(1)
})

test('search, picking papers and moving notes on the map', async ({ page }) => {
  await signUp(page)
  await page.getByLabel('PDF files').first().setInputFiles([COLBERT, LORA])
  await expect(page.locator('.fan-card')).toHaveCount(2)

  await test.step('a picked paper limits the question to it', async () => {
    await page.locator('.fan-card').first().click()
    await expect(page.getByText('Asking only this paper')).toBeVisible()
    await page.locator('.fan-card').first().click()
    await expect(page.getByRole('button', { name: 'Papers to search: All papers' })).toBeVisible()
  })

  await test.step('search opens a paper', async () => {
    await page.keyboard.press('Control+k')
    await page.keyboard.type('lora')
    await page.keyboard.press('Enter')
    await expect(page.locator('.pdf-tools')).toContainText('Page 1 of')
    await page.getByRole('button', { name: 'Next page' }).click()
    await expect(page.locator('.pdf-tools')).toContainText('Page 2 of')
    await page.getByRole('button', { name: 'Close' }).click()
  })

  await test.step('a note stays where it is dragged, and dragging does not select it', async () => {
    for (const title of ['First note', 'Second note']) {
      if (title === 'First note') await page.getByRole('button', { name: 'New note' }).click()
      await page.getByRole('textbox', { name: 'Title' }).fill(title)
      await page.getByRole('button', { name: 'Save note' }).click()
      await expect(page.getByText('Saved.')).toBeVisible()
    }
    await page.getByRole('button', { name: 'Close' }).click()
    await open(page, 'Graph')
    const note = page.locator('.node', { hasText: 'First note' })
    await page.waitForTimeout(800) // the map comes in
    const before = (await note.boundingBox())!
    await page.mouse.move(before.x + 60, before.y + 20)
    await page.mouse.down()
    await page.mouse.move(before.x + 160, before.y + 120, { steps: 8 })
    await page.mouse.up()
    await page.waitForTimeout(1200) // the springs settle
    const after = (await note.boundingBox())!
    expect(Math.abs(after.x - before.x - 100) + Math.abs(after.y - before.y - 100)).toBeLessThan(12)
    await expect(note).toHaveAttribute('aria-pressed', 'false')
    await note.click()
    await expect(note).toHaveAttribute('aria-pressed', 'true')
  })
})
