// SC Cockpit Relay for Companion: every value of the bridge as a variable of this connection,
// $(scb:sc_speed) when the connection is called scb (the default).
//
// The bridge (python -m bridge, port 8766 on this PC) says which variables it has
// (GET /companion/variables) and sends their values as they change (GET /companion/stream).
// A variable the bridge gains in an update is defined here the next time the module connects,
// which it does by itself after every bridge restart. Nothing to import by hand.

const { InstanceBase, InstanceStatus, runEntrypoint } = require('@companion-module/base')
const { SseParser } = require('./sse')

const RETRY_MS = 2000
const SILENT_MS = 45000 // the bridge sends a keep-alive every 15 s: this long without anything = gone

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

class ScCockpitRelay extends InstanceBase {
	async init(config) {
		this.config = config
		this.running = true
		this.version = null
		this.defined = new Set()
		this.loop()
	}

	async destroy() {
		this.running = false
		if (this.abort) this.abort.abort()
	}

	async configUpdated(config) {
		this.config = config
		if (this.abort) this.abort.abort() // the loop connects again, to the new address
	}

	getConfigFields() {
		return [
			{
				type: 'static-text',
				id: 'info',
				width: 12,
				label: 'SC Cockpit Relay',
				value:
					'The bridge runs on this PC (python -m bridge). Its values appear as variables of this ' +
					'connection: keep the name scb, the Razer pages refer to $(scb:...).',
			},
			{ type: 'textinput', id: 'host', label: 'Bridge address', width: 6, default: '127.0.0.1' },
			{ type: 'number', id: 'port', label: 'Port', width: 6, default: 8766, min: 1, max: 65535 },
		]
	}

	base() {
		let host = String((this.config && this.config.host) || '127.0.0.1').trim() || '127.0.0.1'
		if (host.includes(':') && !host.startsWith('[')) host = `[${host}]`
		const port = Number(this.config && this.config.port) || 8766
		return `http://${host}:${port}`
	}

	async loop() {
		let said = ''
		while (this.running) {
			try {
				await this.connectOnce()
			} catch (e) {
				if (!this.running) break
				this.markGone()
				const why = e && e.name === 'AbortError' ? 'connecting again' : (e && e.message) || String(e)
				if (why !== said) {
					this.log('info', `Bridge on ${this.base()}: ${why}`)
					said = why
				}
				this.updateStatus(InstanceStatus.ConnectionFailure, `Bridge not reachable on ${this.base()}: is it running?`)
			}
			if (this.running) await sleep(RETRY_MS)
		}
	}

	async connectOnce() {
		const abort = (this.abort = new AbortController())
		const signal = abort.signal
		const base = this.base()

		const defsRes = await fetch(`${base}/companion/variables`, { signal })
		if (!defsRes.ok) throw new Error(`HTTP ${defsRes.status} on /companion/variables (bridge too old?)`)
		const defs = await defsRes.json()
		this.define(defs)

		const res = await fetch(`${base}/companion/stream`, { signal, headers: { Accept: 'text/event-stream' } })
		if (!res.ok || !res.body) throw new Error(`HTTP ${res.status} on /companion/stream`)
		this.updateStatus(InstanceStatus.Ok)
		this.log('info', `Connected to the bridge on ${base}: ${defs.variables.length} variables`)

		let silent = setTimeout(() => abort.abort(), SILENT_MS)
		const parser = new SseParser((event, data) => this.onEvent(event, data, abort))
		const decoder = new TextDecoder()
		try {
			for await (const chunk of res.body) {
				clearTimeout(silent)
				silent = setTimeout(() => abort.abort(), SILENT_MS)
				parser.push(decoder.decode(chunk, { stream: true }))
			}
		} finally {
			clearTimeout(silent)
		}
		throw new Error('the bridge stopped')
	}

	define(defs) {
		if (defs.version === this.version) return
		this.version = defs.version
		this.defined = new Set(defs.variables.map((v) => v.id))
		this.setVariableDefinitions(defs.variables.map((v) => ({ variableId: v.id, name: v.name })))
	}

	onEvent(event, text, abort) {
		let data
		try {
			data = JSON.parse(text)
		} catch {
			return
		}
		if (event === 'full' && data.build && data.build !== this.version) {
			abort.abort() // the bridge has other variables now: define them again
			return
		}
		if ((event === 'full' || event === 'diff') && data.values) {
			const values = {}
			for (const [id, value] of Object.entries(data.values)) if (this.defined.has(id)) values[id] = value
			this.setVariableValues(values)
		}
	}

	markGone() {
		if (this.defined.has('sc_connected')) this.setVariableValues({ sc_connected: 0 })
	}
}

runEntrypoint(ScCockpitRelay, [])
