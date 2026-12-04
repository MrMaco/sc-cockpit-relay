const test = require('node:test')
const assert = require('node:assert')
const { SseParser } = require('../src/sse')

test('messages in pieces, keep-alives ignored', () => {
	const got = []
	const p = new SseParser((event, data) => got.push([event, data]))
	p.push('event: full\ndata: {"values":{"sc_sp')
	assert.deepStrictEqual(got, [])
	p.push('eed":1}}\n\n: ping\n\nevent: diff\r\ndata: {"values":{}}\r\n\r\n')
	assert.deepStrictEqual(got, [
		['full', '{"values":{"sc_speed":1}}'],
		['diff', '{"values":{}}'],
	])
})

test('data over several lines, and no event name', () => {
	const got = []
	const p = new SseParser((event, data) => got.push([event, data]))
	p.push('data: a\ndata: b\n\n')
	assert.deepStrictEqual(got, [['message', 'a\nb']])
})
