"use strict";

const send = self.postMessage.bind(self);
let shader;

self.onmessage = ({data}) => {
  try {
    if (data.kind === "compile") {
      shader = new Function('"use strict";\n' + data.code + '\nreturn render;')();
      if (typeof shader !== "function") throw new TypeError("Нужна функция render(x, y, strip_pos, t, state).");
      send({kind:"ready"});
      return;
    }
    if (data.kind !== "frame" || !shader) return;
    const state=Object.freeze(Object.assign(Object.create(null),data.state));
    const bytes=new Uint8Array(data.positions.length*4);
    for (const [index,[x,y,strip]] of data.positions.entries()) {
      const value=shader(x,y,strip,data.time,state);
      if (!Array.isArray(value)||value.length!==4||!value.every(Number.isFinite)) {
        throw new TypeError("render должна вернуть массив из четырёх чисел RGBA.");
      }
      for (let channel=0;channel<4;channel++) bytes[index*4+channel]=Math.round(255*Math.max(0,Math.min(1,value[channel])));
    }
    send({kind:"frame",bytes},[bytes.buffer]);
  } catch(error) {
    send({kind:"error",message:String(error?.message??error).slice(0,200)});
  }
};
