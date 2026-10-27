// 출처: LCI-Match Frontend/src/api/mock/index.js (커밋 aa77e7a)의 어댑터 모양. 경로 처리기는 T-13에서 채운다
import { AxiosError } from 'axios'

// [메서드, 경로 패턴(baseURL '/api' 제외), 처리기(쿼리 params, ...경로 인자, 요청 본문) → [status, body] (Promise도 가능)]
const handlers = []

export default async function mockAdapter(config) {
  const method = config.method
  const path = config.url.split('?')[0]
  await new Promise((resolve) => setTimeout(resolve, 200))
  let status = 404
  let data = { detail: '예시 데이터에 없는 경로입니다.' }
  for (const [m, pattern, handler] of handlers) {
    const found = method === m && path.match(pattern)
    if (!found) continue
    const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
    ;[status, data] = await handler(config.params ?? {}, ...found.slice(1).map(decodeURIComponent), body)
    break
  }
  const response = { data, status, statusText: String(status), headers: {}, config, request: {} }
  if (status >= 400) throw new AxiosError(`Request failed with status code ${status}`, String(status), config, null, response)
  return response
}
