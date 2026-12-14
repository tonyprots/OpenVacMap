// Pass the entire file to Playwright page.evaluate(). No page mutations or requests.
() => {
  const result = {favicon:'missing', overflow:[], gaps:[], modalGaps:[], contrast:[]}
  const href = document.querySelector('link[rel~="icon"]')?.getAttribute('href')
  if (href) {
    result.favicon = 'invalid'
    try {
      const comma = href.indexOf(','), type = href.slice(0, comma)
      if (/^data:image\/svg\+xml(?:;|$)/i.test(type)) {
        const payload = decodeURIComponent(href.slice(comma + 1))
        const xml = /;base64$/i.test(type) ? atob(payload) : payload
        const svg = new DOMParser().parseFromString(xml, 'image/svg+xml').documentElement
        if (svg.localName === 'svg' && svg.namespaceURI === 'http://www.w3.org/2000/svg' &&
            !svg.querySelector('parsererror')) result.favicon = 'ok'
      }
    } catch { /* Leave the diagnostic in the result. */ }
  }

  const root = document.querySelector('dialog[open]') || document.body
  const label = e => e.id ? '#' + e.id : e.dataset.act || e.localName + (e.classList.length ? '.' + e.classList[0] : '')
  const visible = e => e.offsetWidth && e.offsetHeight && getComputedStyle(e).visibility === 'visible'
  const doc = document.documentElement
  if (doc.scrollWidth > doc.clientWidth + 1) result.overflow.push(['document', doc.scrollWidth - doc.clientWidth])
  for (const e of document.querySelectorAll('body,header,main,aside,dialog[open],.surface,.actions,.detailtop,.maphead,.mapfoot')) {
    if (visible(e) && e.scrollWidth > e.clientWidth + 1) result.overflow.push([label(e), e.scrollWidth - e.clientWidth])
  }

  // Check independent blocks, including wrapped controls and grid rows.
  // A segmented control counts as one block. Ignore overlays and artwork.
  const groups = 'main,aside,dialog[open],.surface,.actions,.levels,.selection,.profiles,.profile-editor,' +
    '.welcome-actions,.welcome-links,.metrics,.summary,.palette,.zone-tabs,.zone-tools,.opt-body,.opt-block>div,' +
    '.mode-picker,.cmd-form,.journal-columns,.run-items,.month-grid,.report-body,#past-body,.access-options'
  for (const group of document.querySelectorAll(groups)) {
    const boxes = Array.from(group.children)
      .filter(e => visible(e) && !['absolute','fixed'].includes(getComputedStyle(e).position))
      .map(e => ({e, rect:e.getBoundingClientRect()}))
    for (let i=0; i<boxes.length; i++) {
      const {e,rect:a} = boxes[i]
      for (const {e:other,rect:b} of boxes.slice(i+1)) {
        const distance = Math.max(a.left-b.right, b.left-a.right, a.top-b.bottom, b.top-a.bottom)
        if (distance + 0.01 >= 8) continue
        const issue = [label(group), label(e), label(other), Math.round(distance*100)/100]
        result.gaps.push(issue)
        if (group.closest('dialog')) result.modalGaps.push(issue)
      }
    }
  }

  // WCAG contrast for HTML text over the app's solid sRGB backgrounds.
  const rgb = css => css.match(/[\d.]+/g).map(Number)
  const over = ([r,g,b,a=1], base) => [r,g,b].map((v,i) => v*a + base[i]*(1-a))
  const luminance = color => color.reduce((sum,c,i) => {
    const v = c/255
    return sum + [0.2126,0.7152,0.0722][i] * (v <= 0.04045 ? v/12.92 : ((v+0.055)/1.055)**2.4)
  }, 0)
  const cache = new Map()
  function background(e) {
    if (!e) return [255,255,255]
    if (!cache.has(e)) cache.set(e, over(rgb(getComputedStyle(e).backgroundColor),background(e.parentElement)))
    return cache.get(e)
  }
  const texts = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  const checked = new Set()
  for (let t=texts.nextNode(); t; t=texts.nextNode()) {
    const e = t.parentElement
    if (!t.data.trim() || checked.has(e) || !(e instanceof HTMLElement) || !visible(e) ||
        e.closest(':disabled,script,style,noscript,option')) continue
    checked.add(e)
    const style = getComputedStyle(e), size = parseFloat(style.fontSize)
    const min = size >= 24 || (size >= 18.667 && Number(style.fontWeight) >= 700) ? 3 : 4.5
    const bg = background(e), a = luminance(bg), b = luminance(over(rgb(style.color),bg))
    const ratio = (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05)
    if (ratio < min) result.contrast.push([label(e), Number(ratio.toFixed(2)), min])
  }
  return result
}
