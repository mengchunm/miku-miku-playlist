// Decodes atlas WebPs off the main thread. WebKit decodes createImageBitmap(blob) on
// the main thread (~90 ms for a large atlas, a visible hitch in an intro); in a worker
// it does not. The bitmap is transferred back, already decoded, same pixels.
self.onmessage = async (event: MessageEvent<{ id: number, blob: Blob }>) => {
  const { id, blob } = event.data
  const reply = self as unknown as Worker
  try {
    const bitmap = await createImageBitmap(blob)
    reply.postMessage({ id, bitmap }, [bitmap])
  } catch {
    reply.postMessage({ id })
  }
}
