// build.py supplies a temporary output folder. Use the actual CT renderer.
import {writeFileSync} from 'node:fs'
import {join} from 'node:path'
import {createRequire} from 'node:module'
import {defaults, alternateView, drawPanel, drawGuide, drawWheel, drawSide, tilingPage, chartSample} from '../../deck/layout.js'
import samples from './history.json' with {type:'json'}

const {createCanvas} = createRequire(new URL('../../deck/package.json',import.meta.url))('canvas')
const output = process.argv[2]
if (!output) throw Error('Run scripts/ct-guide/build.py to generate the guide')

function write(name, draw, width=360, height=270) {
  const canvas = createCanvas(width*4,height*4)
  const ctx = canvas.getContext('2d')
  ctx.scale(4,4)
  draw(ctx)
  writeFileSync(join(output,name+'.png'),canvas.toBuffer())
}
const [system,cooling,gaming,desktop] = defaults.pages
const history = samples.map(chartSample)
// Example letters for this PC. The dashboard resolves live letters from Windows.
const exampleLetters = {P2:'C:', T500:'G:', 'BX500-1':'D:', 'BX500-2':'F:'}
const latest = samples.at(-1)
const sample = {...latest, disks:latest.disks.map(d=>({...d,drive_letter:exampleLetters[d.label]}))}
write('status',drawPanel(sample,system,history))
write('drives',drawPanel(sample,system,history,[],'status-drives'))
write('charts',drawPanel(sample,alternateView(system),history,['cpu','disk-temps']))
write('desktop',drawPanel({},desktop))
write('guide',drawGuide(system))
write('wheel',drawWheel(sample,system,0,4),240,240)
const tilePage=tilingPage(desktop)
const tileSample={...sample,tile:{layout:'center',position:1,count:4,width:2540,height:1372,gap:10}}
write('tiling',ctx => {
  drawSide(true,tileSample,tilePage,3)(ctx)
  ctx.translate(66,0)
  drawPanel(tileSample,tilePage)(ctx)
  ctx.translate(366,0)
  drawSide(false,tileSample,tilePage,3)(ctx)
},492,270)

const game = {...sample, cpu_pct:53,gpu_pct:97,cpu_power_w:86,gpu_power_w:291,
  gpu_vram_used_gb:8.5,ram_used_gb:25.1,
  game:{state:'live',app:'FlightSimulator2024',target:60, fps:51,avg:53,low:42,frame:19.61,spikes:2,
    history:Array.from({length:60},(_,i)=>Math.round(54+3*Math.sin(i/4)+Math.cos(2*i)-10*Math.exp(-((i-32)**2)/8)))}
}
game.game.history[59]=game.game.fps
write('gaming',drawPanel(game,gaming))
write('gaming-wheel',drawWheel(game,gaming,2,4),240,240)

const coolingSamples = Array.from({length:60},(_,i)=>{
  const rise=Math.exp(-((i-31)**2)/140)
  const lag=Math.exp(-((i-36)**2)/160)
  const temp=46+17*rise+4*Math.sin(i/3)+2*Math.sin(i*2)
  const gpuTemp=50+10*lag+1.6*Math.cos(i/3)
  return {cpu_temp_c:Math.round(temp),gpu_temp_c:Math.round(gpuTemp),cpu_pct:18,gpu_pct:31,
    case_fans:[[2,Math.round(670+362*lag+50*Math.cos(i/3)+13*Math.sin(i))]],case_fan_pcts:{2:19.6},
    aio_rpm:Math.round(2399+7*Math.sin(3*i)+10*Math.cos(i/3)),aio_pct:80,
    gpu_fan_rpms:{1:Math.round(988+220*lag+10*Math.sin(i/2)),2:Math.round(999+204*lag+11*Math.cos(i/2))},
    gpu_fan_pcts:{1:53,2:53}}
})
const h=coolingSamples.map(chartSample)
write('cooling',drawPanel(coolingSamples.at(-1),cooling,h))
write('cooling-detail',drawPanel(coolingSamples.at(-1),cooling,h,[],'cool-case'))
write('case-preview',drawWheel({fan:{mode:'Manual',manual:30,target:30,message:'Active'},
  case_fans:[[2,1030]],case_fan_pcts:{2:30}},cooling,1,4),240,240)
write('case-active',drawWheel({fanEditing:true,fan:{mode:'Manual',manual:35,target:35,message:'Active'},
  case_fans:[[2,1180]],case_fan_pcts:{2:35}},cooling,1,4),240,240)
