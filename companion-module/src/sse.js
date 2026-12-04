// A small reader for Server-Sent Events (text/event-stream), as the bridge sends them:
//   event: full\ndata: {...}\n\n      event: diff\ndata: {...}\n\n      : ping\n\n
// Text comes in pieces; a message is complete at an empty line.

class SseParser {
	constructor(onEvent) {
		this.onEvent = onEvent
		this.buf = ''
		this.event = ''
		this.data = []
	}

	push(text) {
		this.buf += text
		let i
		while ((i = this.buf.indexOf('\n')) >= 0) {
			let line = this.buf.slice(0, i)
			this.buf = this.buf.slice(i + 1)
			if (line.endsWith('\r')) line = line.slice(0, -1)
			this.line(line)
		}
	}

	line(line) {
		if (line === '') {
			if (this.data.length) this.onEvent(this.event || 'message', this.data.join('\n'))
			this.event = ''
			this.data = []
			return
		}
		if (line.startsWith(':')) return // a comment: the bridge's keep-alive
		const colon = line.indexOf(':')
		const field = colon < 0 ? line : line.slice(0, colon)
		let value = colon < 0 ? '' : line.slice(colon + 1)
		if (value.startsWith(' ')) value = value.slice(1)
		if (field === 'event') this.event = value
		else if (field === 'data') this.data.push(value)
	}
}

module.exports = { SseParser }
