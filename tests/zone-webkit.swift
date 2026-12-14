// System WebKit may compute getScreenCTM differently from Playwright WebKit.
// Get mouse coordinates from actual marker positions in the DOM. Check cells
// and visible corners separately, without a control bridge, account or network.
import AppKit
import WebKit

@MainActor final class ZoneTest: NSObject, NSApplicationDelegate, WKNavigationDelegate {
    private var web: WKWebView!
    private var window: NSWindow!

    func applicationDidFinishLaunching(_ notification: Notification) {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        // The test window sits behind other windows. Keep rendering active
        // while waiting two frames between a gesture and the geometry check.
        config.preferences.inactiveSchedulingPolicy = .none
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1320, height: 860),
                          styleMask: [.titled, .resizable], backing: .buffered, defer: false)
        window.contentView = web
        window.alphaValue = 0.01
        window.ignoresMouseEvents = true
        window.orderBack(nil)
        let page = URL(fileURLWithPath: CommandLine.arguments[1]).standardizedFileURL
        web.loadFileURL(page, allowingReadAccessTo: page.deletingLastPathComponent())
        DispatchQueue.main.asyncAfter(deadline: .now()+30) { print("WebKit timed out. If the screen is asleep, rerun with --offscreen."); exit(3) }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        let test = """
        if (window.webkit?.messageHandlers?.openvacmap) throw Error('Expected an isolated page')
        // Separate mode for a sleeping display. Simulate visibility and frame
        // updates on an isolated page while WebKit continues to compute geometry.
        const offscreen = \(CommandLine.arguments.contains("--offscreen") ? "true" : "false")
        if (offscreen) {
          Object.defineProperty(document,'hidden',{value:false})
          const callbacks=new Map()
          let id=0, stamp=performance.now()
          window.requestAnimationFrame=cb=>{callbacks.set(++id,cb);return id}
          window.cancelAnimationFrame=key=>callbacks.delete(key)
          window.advanceFrame=()=>{
            stamp+=1000/60
            for(const [key,cb] of [...callbacks]){
              if(callbacks.delete(key))cb(stamp)
            }
            document.documentElement.getBoundingClientRect()
          }
        }
        if(!setStatus({model:'roborock.vacuum.a51',rooms:[],local:true,state:'charging',battery:95,fan:102,water:202,floor:1,
          hardware:{...modelCatalog['roborock.vacuum.a51'],knownModel:true,map:true,settings:true,presets:true,history:true,maintenance:true}}))throw Error('Rejected simulated status')
        live=true
        scope='zone'
        function center(node){
          const b=node.getBoundingClientRect()
          return [b.x+b.width/2,b.y+b.height/2]
        }
        function marker(x,y){
          const mark=document.createElementNS('http://www.w3.org/2000/svg','circle')
          mark.setAttribute('cx',x)
          mark.setAttribute('cy',y)
          mark.setAttribute('r',1)
          document.querySelector('#map-plane').append(mark)
          const point=center(mark)
          mark.remove()
          return point
        }
        function send(name,[clientX,clientY]){
          const box=document.querySelector('#viewport')
          // The synthetic pointer is not registered with the OS for capture.
          box.setPointerCapture=()=>{}
          box.dispatchEvent(new PointerEvent('pointer'+name,{clientX,clientY,isPrimary:true,pointerType:'mouse',
            pointerId:17,button:0,buttons:name==='up'?0:1,bubbles:true}))
        }
        const tick=async()=>{
          if(offscreen){window.advanceFrame();window.advanceFrame();return}
          await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
        }
        const errors=[]
        const cases=[
          [220,158,1,0,0,'2d',0],
          [130,270,1,0,0,'2d',0],
          [220,158,1.8,53,-41,'2d',0],
          [220,158,2,43,-50,'3d',23],
          [180,218,1.6,13,-21,'2d',93],
          [220,158,3,-24,-26,'2d',0],
          [260,140,2,42,-30,'2d',-34],
          [230,204,2.2,-50,17,'3d',90]
        ]
        for (const [w,h,z,m,n,mode,rotation] of cases){
          resetZoom();zone=null
          frame={floor:1,mapId:'a'.repeat(32),scene:{width:w,height:h,cells:btoa(String.fromCharCode(135).repeat(w*h))}}
          zoom=z;dx=m;dy=n;view=mode;angle=rotation;draw()
          await tick()
          const expected=[Math.round(w*.4),Math.round(h*.42),Math.round(w*.59),Math.round(h*.58)]
          const start=marker(expected[0],expected[1]),end=marker(expected[2],expected[3])
          if(![start,end].every(p=>document.elementFromPoint(...p)?.closest('#viewport')))throw Error('Marker outside the map viewport')
          send('down',start)
          send('move',end)
          await tick()
          for (const phase of ['move','up']){
            if (phase==='up'){send('up',end);await tick()}
            const corners=Array.from(document.querySelectorAll('.map-zone circle'),center)
            if (JSON.stringify(zone)!==JSON.stringify(expected) || ![start,end].every(p=>
              corners.some(c=>Math.hypot(p[0]-c[0],p[1]-c[1])<.75)))errors.push({mode,z,rotation,phase,expected,zone})
          }
        }
        return JSON.stringify({cases:cases.length,offscreen,errors})
        """
        Task {
            do {
                let value = try await web.callAsyncJavaScript(test, arguments: [:], in: nil, contentWorld: .page)
                guard let text = value as? String,
                      let result = try JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any],
                      let errors = result["errors"] as? [Any] else { exit(1) }
                print(text)
                exit(errors.isEmpty ? 0 : 1)
            } catch { print(error); exit(1) }
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let probe = MainActor.assumeIsolated { ZoneTest() }
app.delegate = probe
app.run()
