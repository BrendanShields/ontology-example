import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { FeatureRow, Focus, Loaded, ServiceRow, View } from '../types'
import { runView } from './pgq'

// The product graph as a pane. It follows the file Claude last read or edited
// and shows what that file is for (feature, capability, service) and what
// breaks if it changes, then every feature and every service ranked by blast
// radius. It draws what `pgq view` reports and works nothing out itself: the
// graph and the per-file map are built and tested in product-graph/.

const PANE = 'product-graph'
const TITLE = 'Product graph'
const FILE_TOOLS = /^(Read|Edit|Write|NotebookEdit)$/
const SERVICES_SHOWN = 8

const loaded = atom({ plugin: 'product-graph', key: 'loaded' } as const, null, {
  shape: 'pgq-view-1',
})
const focus = atom({ plugin: 'product-graph', key: 'focus' } as const, null)
const project = atom({ plugin: 'product-graph', key: 'project' } as const, null)
const feature = atom({ plugin: 'product-graph', key: 'feature' } as const, null)

async function refresh($: EngineInterface): Promise<void> {
  const ran = await runView($, {
    project: await read($, project),
    file: await read($, focus),
  })
  const next: Loaded =
    ran.status === 'ok' ? { status: 'ok', view: ran.view as View } : ran
  await update($, loaded, () => next)
}

function list(items: string[], none = 'none'): string {
  return items.length === 0 ? none : items.join(' · ')
}

function heat(share: number): 'error' | 'warning' | 'success' {
  return share >= 0.5 ? 'error' : share >= 0.2 ? 'warning' : 'success'
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'graph',
      description: 'Show the product graph: what this file is for and what it breaks',
    })
    void refresh($)

    return next(e)
  })

  on('command.run', { command: 'graph' }, async ($, e) => {
    const asked = (e.args ?? '').trim()

    if (asked !== '') {
      await update($, focus, () => asked)
    }
    await refresh($)
    await $.ui.open({ id: PANE, title: TITLE })

    return { text: 'Product graph pane opened.' }
  })

  on('turn.complete', async ($, e, next) => {
    void refresh($)

    return next(e)
  })

  // Follow the file in hand. Each hook lets the call run first and only
  // watches: a call it fails to follow still runs, and the `.catch` hands it on.
  on('tool.call', { tool: FILE_TOOLS }, async ($, e, next) => {
    const ran = await next(e)
    const input = e as { file_path?: string; notebook_path?: string }
    const file = input.file_path ?? input.notebook_path

    if (ran.deny === undefined && ran.isError !== true && file) {
      await update($, focus, () => file)
      void refresh($)
    }

    return ran
  }).catch(($, e, next) => next(e))

  // One line above the prompt: the file in hand, what it serves, what it breaks.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const state = await read($, loaded)

    if (e.props.hasSurvey || state === null || state.status !== 'ok') {
      return next(e)
    }
    const seen = state.view.focus

    if (seen === null || !('mapped' in seen) || !seen.mapped) {
      return next(e)
    }
    const { Box, Text } = $.ui.resolve(e)
    const share = seen.radius.length / Math.max(1, state.view.total_services)

    return (
      <Box>
        <Text color="suggestion">◆ {list(seen.services)}</Text>
        <Text> → {list(seen.features, 'no feature')}</Text>
        <Text color={heat(share)}>
          {' '}
          · {seen.radius.length} of {state.view.total_services} services downstream
        </Text>
      </Box>
    )
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Button, Progress, Text } = $.ui.resolve(e)
    const state = await read($, loaded)

    if (state === null) {
      return <Text dimColor>Reading the product graph…</Text>
    }
    if (state.status === 'error') {
      return (
        <Box flexDirection="column" gap={1}>
          <Text color="error">pgq view failed</Text>
          <Text>{state.message}</Text>
          <Button key="retry" label="Try again" onPress={() => refresh($)} />
        </Box>
      )
    }

    const { view } = state
    const here = view.projects.find(one => one.name === view.project)
    const wanted = await read($, feature)
    const open: FeatureRow | undefined = view.features.find(one => one.key === wanted)

    if (here === undefined) {
      return (
        <Box flexDirection="column" gap={1}>
          <Text color="warning">No repo map yet.</Text>
          <Text>Build one: python -I pg/build.py projects/&lt;name&gt; --repo &lt;checkout&gt;</Text>
        </Box>
      )
    }

    const focusCard = (seen: Focus) => {
      if ('self' in seen) {
        return (
          <Box flexDirection="column">
            <Text bold>{seen.path}</Text>
            <Text dimColor>product-graph · {seen.purpose || 'not in MAP.md yet'}</Text>
          </Box>
        )
      }
      if (!seen.mapped) {
        return (
          <Box flexDirection="column">
            <Text bold>{seen.path}</Text>
            <Text dimColor>
              {seen.project === null
                ? 'Not in any repo map.'
                : `No service or module in ${seen.project} claims this file.`}
            </Text>
          </Box>
        )
      }
      const share = seen.radius.length / Math.max(1, view.total_services)

      return (
        <Box flexDirection="column">
          <Text bold wrap="truncate-start">{seen.path}</Text>
          <Text color="suggestion">  ▸ feature     {list(seen.features)}</Text>
          <Text>  ▸ capability  {list(seen.capabilities)}</Text>
          <Text>  ▸ service     {list(seen.services)}</Text>
          <Progress
            label="Blast radius"
            value={seen.radius.length}
            max={Math.max(1, view.total_services)}
            valueText={`${seen.radius.length} of ${view.total_services} services`}
            color={heat(share)}
          />
          {seen.radius.length > 0 && (
            <Text dimColor wrap="truncate-end">  breaks: {list(seen.radius)}</Text>
          )}
          {seen.owners.length > 0 && (
            <Text dimColor>  owner: {list(seen.owners)}</Text>
          )}
          {seen.evidence.map(one => (
            <Text dimColor wrap="truncate-end">
              {'  '}✓ {one.fact}
              {one.line === null ? '' : ` (line ${one.line})`}
            </Text>
          ))}
        </Box>
      )
    }

    const serviceBar = (row: ServiceRow) => (
      <Progress
        label={row.label}
        value={row.radius.length}
        max={Math.max(1, view.total_services)}
        valueText={
          `${row.radius.length} break` +
          (row.incidents > 0 ? ` · ${row.incidents} incident${row.incidents === 1 ? '' : 's'}` : '')
        }
        color={heat(row.radius.length / Math.max(1, view.total_services))}
      />
    )

    return (
      <Box flexDirection="column" gap={1}>
        <Box flexDirection="column">
          <Text bold>
            ◆ {here.name} · {here.features} features · {here.services} services
          </Text>
          <Progress
            label="Files mapped"
            value={here.mapped}
            max={Math.max(1, here.files)}
            valueText={`${here.mapped} of ${here.files}`}
            color="suggestion"
          />
          <Text dimColor>
            map at {view.commit ?? '?'}
            {view.fresh === null ? '' : view.fresh ? ' · ✓ matches HEAD' : ' · behind HEAD: rebuild'}
          </Text>
          {view.projects.length > 1 && (
            <Box>
              {view.projects.map(one => (
                <Button
                  key={`project-${one.name}`}
                  plain
                  label={(one.name === here.name ? '● ' : '○ ') + one.name + '  '}
                  onPress={async () => {
                    await update($, project, () => one.name)
                    await update($, feature, () => null)
                    await refresh($)
                  }}
                />
              ))}
            </Box>
          )}
        </Box>

        {view.focus === null ? (
          <Text dimColor>Open or edit a file and its place in the product shows here.</Text>
        ) : (
          focusCard(view.focus)
        )}

        <Box flexDirection="column">
          <Text dimColor>Features</Text>
          {view.features.map(row => (
            <Button
              key={`feature-${row.key}`}
              plain
              label={`${open?.key === row.key ? '▼' : '▶'} ${row.label}  (${row.services.length} services)`}
              onPress={() =>
                update($, feature, current => (current === row.key ? null : row.key))
              }
            />
          ))}
          {open !== undefined && (
            <Box flexDirection="column">
              <Text color="suggestion">  {list(open.capabilities)}</Text>
              <Text>  built by  {list(open.services)}</Text>
              {open.radius.length > 0 && (
                <Text dimColor>  also reached through  {list(open.radius)}</Text>
              )}
            </Box>
          )}
        </Box>

        <Box flexDirection="column">
          <Text dimColor>Services, by how many others break when they change</Text>
          {view.services.slice(0, SERVICES_SHOWN).map(serviceBar)}
          {view.services.length > SERVICES_SHOWN && (
            <Text dimColor>
              … {view.services.length - SERVICES_SHOWN} more with a smaller blast radius
            </Text>
          )}
        </Box>
        <Button key="refresh" label="Refresh" onPress={() => refresh($)} />
      </Box>
    )
  })
}
