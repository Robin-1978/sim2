import {useEffect, useRef, useState} from "react";
import {readStored, store} from "./api";

const key = "sim2.game.sound";

function createAmbient() {
  const context = new AudioContext();
  const buffer = context.createBuffer(1, context.sampleRate * 3, context.sampleRate);
  const samples = buffer.getChannelData(0);
  let sample = 0;
  for (let index = 0; index < samples.length; index++) {
    sample = (sample + 0.02 * (Math.random() * 2 - 1)) / 1.02;
    samples[index] = sample * 3.2;
  }
  const source = context.createBufferSource();
  source.buffer = buffer;
  source.loop = true;
  const filter = context.createBiquadFilter();
  filter.type = "lowpass";
  const volume = context.createGain();
  volume.gain.value = 0.12;
  source.connect(filter).connect(volume).connect(context.destination);
  source.start();
  return {context, filter};
}

export function useAmbient(theme: string) {
  const [enabled, setEnabled] = useState(readStored<boolean>(key) === true);
  const [error, setError] = useState("");
  const audio = useRef<ReturnType<typeof createAmbient> | null>(null);
  function start() {
    if (typeof AudioContext === "undefined") {
      setError("当前浏览器不支持环境音。");
      return;
    }
    audio.current ??= createAmbient();
    void audio.current.context.resume().catch(() => setError("浏览器未开启环境音。"));
  }
  useEffect(() => {
    if (!enabled) return;
    function gesture() {if (!audio.current) start();}
    window.addEventListener("pointerdown", gesture, {once: true});
    window.addEventListener("keydown", gesture, {once: true});
    return () => {
      window.removeEventListener("pointerdown", gesture);
      window.removeEventListener("keydown", gesture);
    };
  }, [enabled]);
  useEffect(() => {
    const current = audio.current;
    if (!current) return;
    const cutoff: Record<string, number> = {harbor: 520, quay: 620, gatehouse: 430, workshop: 340, sky: 880};
    current.filter.frequency.setTargetAtTime(cutoff[theme] || 520, current.context.currentTime, .6);
  }, [enabled, theme]);
  useEffect(() => () => {void audio.current?.context.close();}, []);

  function toggle() {
    if (enabled) void audio.current?.context.suspend();
    else start();
    setEnabled(!enabled);
    store(key, !enabled);
  }
  return {enabled, toggle, error};
}
