import { expect, test } from 'claude-code/testing'

const PANE = {
  plugin: 'product-graph',
  component: 'Pane',
  requestId: 'product-graph',
  props: {
    title: 'Product graph',
    isFocused: false,
    bodyColumns: 48,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 40 },
    view: {},
  },
} as const

// What `pgq view --format json` prints for the OTel Demo, cut to what the mod draws.
const VIEW = {
  version: 1,
  project: 'otel-demo',
  projects: [
    { name: 'otel-demo', repository: 'https://github.com/open-telemetry/opentelemetry-demo', services: 21, features: 9, files: 711, mapped: 355 },
    { name: 'eshop', repository: 'https://github.com/dotnet/eShop', services: 17, features: 5, files: 1111, mapped: 611 },
  ],
  focus: {
    path: 'src/cart/src/services/CartService.cs',
    project: 'otel-demo',
    mapped: true,
    services: ['cart'],
    capabilities: ['Manage cart', 'Place order'],
    features: ['Shopping cart', 'Checkout'],
    owners: ['@open-telemetry/demo-approvers'],
    radius: ['agent', 'checkout', 'frontend', 'mcp'],
    definitions: ['CartService', 'AddItem', 'GetCart', 'EmptyCart'],
    evidence: [],
  },
  fresh: null,
  commit: 'a099e92e3110',
  total_services: 21,
  features: [
    { key: 'feature/manage-cart', label: 'Shopping cart', capabilities: ['Manage cart'], services: ['cart', 'valkey-cart'], radius: ['checkout', 'frontend'] },
  ],
  services: [
    { key: 'service/flagd', label: 'flagd', kind: 'flag_service', path: 'src/flagd', files: 1, capabilities: [], callers: ['cart'], radius: ['ad', 'agent', 'cart', 'chatbot', 'checkout', 'email', 'fraud-detection', 'frontend', 'mcp', 'payment', 'product-catalog', 'recommendation', 'shipping'], incidents: 0, changes: 0 },
    { key: 'service/cart', label: 'cart', kind: 'application', path: 'src/cart', files: 25, capabilities: ['Manage cart'], callers: ['checkout', 'frontend'], radius: ['agent', 'checkout', 'frontend', 'mcp'], incidents: 1, changes: 23 },
  ],
}

const RUN = {
  command: 'graph',
  args: '',
  origin: { kind: 'composer' },
  presentation: { isFullscreen: true, columns: 120 },
} as const

const ran = (stdout: string, exitCode = 0) => ({
  value: {
    exitCode,
    stdout,
    stderr: exitCode === 0 ? '' : stdout,
    isStdoutTruncated: false,
    isStderrTruncated: false,
  },
})

const SCRIPT = '/repo/product-graph/claude-plugin/scripts/pgq.py'

test('the pane shows what the file in hand is for and what it breaks, on every surface', async ($, on) => {
  on('command.register', () => ({ value: { command: 'graph' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.cwd', () => ({ value: '/repo/product-graph' }))
  on('fs.stat', (_, e) =>
    e.path === SCRIPT
      ? { value: { kind: 'file', size: 1, mtimeMs: 0, isLink: false } }
      : { deny: 'missing' },
  )
  const calls: (readonly string[])[] = []
  on('process.run', (_, e) => {
    calls.push(e.argv)

    return ran(JSON.stringify(VIEW))
  })

  await $.session.start({ cwd: '/repo/product-graph', surface: 'desktop', isInteractive: true })
  await $.command.run({ ...RUN, args: 'src/cart/src/services/CartService.cs' })

  expect(calls.at(-1)).toEqual([
    'python3', SCRIPT, 'view', '--format', 'json', '--file', 'src/cart/src/services/CartService.cs',
  ])

  for (const surface of ['terminal', 'desktop', 'vscode', 'mobile'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })

    expect((await ui.find({ type: 'Text', text: /▸ feature/ }))?.text).toContain('Shopping cart · Checkout')
    expect((await ui.find({ type: 'Text', text: /breaks:/ }))?.text).toContain('checkout · frontend')
    expect(await ui.find({ type: 'Text', text: /otel-demo · 9 features · 21 services/ })).toBeDefined()
    await ui.unmount()
  }
})

test('a failing pgq run is shown, not hidden', async ($, on) => {
  on('command.register', () => ({ value: { command: 'graph' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.cwd', () => ({ value: '/repo' }))
  on('fs.stat', () => ({ value: { kind: 'file', size: 1, mtimeMs: 0, isLink: false } }))
  on('process.run', () => ran('pgq: no product-graph folder found. Set PG_HOME to it.', 2))

  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })

  expect((await ui.find({ type: 'Text', text: /PG_HOME/ }))?.text).toContain('no product-graph folder')
  await ui.unmount()
})

test("started in a product's checkout beside the monorepo, pgq is still found", async ($, on) => {
  on('command.register', () => ({ value: { command: 'graph' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.cwd', () => ({ value: '/home/user/opentelemetry-demo' }))
  on('fs.stat', (_, e) =>
    e.path === '/home/user/ontology-example/product-graph/claude-plugin/scripts/pgq.py'
      ? { value: { kind: 'file', size: 1, mtimeMs: 0, isLink: false } }
      : { deny: 'missing' },
  )
  on('fs.list', (_, e) => ({
    value:
      e.path === '/home/user'
        ? [
            { name: 'ontology-example', kind: 'dir', size: 0, mtimeMs: 0, isLink: false },
            { name: 'opentelemetry-demo', kind: 'dir', size: 0, mtimeMs: 0, isLink: false },
          ]
        : [],
  }))
  const calls: { argv: readonly string[]; cwd?: string }[] = []
  on('process.run', (_, e) => {
    calls.push({ argv: e.argv, cwd: e.init?.cwd })

    return ran(JSON.stringify(VIEW))
  })

  await $.command.run(RUN)

  expect(calls.at(-1)?.argv[1]).toBe('/home/user/ontology-example/product-graph/claude-plugin/scripts/pgq.py')
  expect(calls.at(-1)?.cwd).toBe('/home/user/opentelemetry-demo')
})

test('the band names the service and features of the file in hand', async ($, on) => {
  on('command.register', () => ({ value: { command: 'graph' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('session.cwd', () => ({ value: '/repo' }))
  on('fs.stat', () => ({ value: { kind: 'file', size: 1, mtimeMs: 0, isLink: false } }))
  on('process.run', () => ran(JSON.stringify(VIEW)))

  await $.command.run(RUN)
  const ui = await $.ui.mount({ plugin: 'product-graph', component: 'AbovePrompt', props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 1, bodyColumns: 120, scroll: { offset: 0, bodyRows: 1 }, view: {} }, surface: 'terminal' })

  expect((await ui.find({ type: 'Text', text: /services downstream/ }))?.text).toContain('4 of 21')
  await ui.unmount()
})
