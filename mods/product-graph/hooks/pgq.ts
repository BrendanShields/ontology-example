import type { EngineInterface } from 'claude-code'

// Runs `pgq view --format json` and hands back what it printed. pgq lives in
// product-graph/claude-plugin/scripts/ of the monorepo and needs only python3.

export type Ran =
  | { status: 'ok'; view: unknown }
  | { status: 'error'; message: string }

const SCRIPT = 'product-graph/claude-plugin/scripts/pgq.py'

async function exists($: EngineInterface, path: string): Promise<boolean> {
  try {
    await $.fs.stat(path)

    return true
  } catch {
    return false
  }
}

async function children($: EngineInterface, dir: string): Promise<string[]> {
  try {
    return (await $.fs.list(dir))
      .filter(entry => entry.kind === 'dir' && !entry.name.startsWith('.'))
      .slice(0, 40)
      .map(entry => `${dir}/${entry.name}`)
  } catch {
    return []
  }
}

// The monorepo: the nearest folder, from the session's own upwards, that holds
// pgq. Failing that, a folder inside the session's own or beside it, because a
// product's checkout (where the graph matters most) often sits next to the monorepo.
export async function findRoot($: EngineInterface): Promise<string | null> {
  const start = await $.session.cwd()
  let dir = start

  for (let depth = 0; depth < 12; depth += 1) {
    if (await exists($, `${dir}/${SCRIPT}`)) {
      return dir
    }
    const parent = dir.replace(/\/[^/]+\/?$/, '')

    if (parent === dir || parent === '') {
      break
    }
    dir = parent
  }

  const parent = start.replace(/\/[^/]+\/?$/, '')
  const near = [...(await children($, start)), ...(parent ? await children($, parent) : [])]

  for (const folder of near) {
    if (await exists($, `${folder}/${SCRIPT}`)) {
      return folder
    }
  }

  return null
}

export async function runView(
  $: EngineInterface,
  options: { project: string | null; file: string | null },
): Promise<Ran> {
  const root = await findRoot($)

  if (root === null) {
    return {
      status: 'error',
      message: `No ${SCRIPT} here. Start Claude Code inside the monorepo, or beside it.`,
    }
  }
  const argv = ['python3', `${root}/${SCRIPT}`, 'view', '--format', 'json']

  if (options.project !== null) {
    argv.push('--project', options.project)
  }
  if (options.file !== null) {
    argv.push('--file', options.file)
  }
  try {
    // Run where the session is, so pgq can match the checkout to its project.
    const ran = await $.process.run(argv, {
      cwd: await $.session.cwd(),
      timeoutMs: 15_000,
    })

    if (ran.exitCode !== 0) {
      return {
        status: 'error',
        message: (ran.stderr || ran.stdout).trim().slice(0, 400),
      }
    }

    return { status: 'ok', view: JSON.parse(ran.stdout) as unknown }
  } catch (error) {
    return { status: 'error', message: String(error).slice(0, 400) }
  }
}
