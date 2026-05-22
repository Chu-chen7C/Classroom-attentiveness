/// <reference types="react" />
/// <reference lib="dom" />

// 全局变量和类型声明
// ESLint 配置: @typescript-eslint/no-unused-vars: off

// 浏览器全局变量
// declare const localStorage: Storage;
declare const window: Window & typeof globalThis;
declare const document: Document;
declare const console: Console;
declare const fetch: typeof globalThis.fetch;
declare const navigator: Navigator;
declare const AbortController: typeof globalThis.AbortController;
declare const setTimeout: typeof globalThis.setTimeout;
declare const clearTimeout: typeof globalThis.clearTimeout;
declare const setInterval: typeof globalThis.setInterval;
declare const clearInterval: typeof globalThis.clearInterval;
declare const requestAnimationFrame: typeof globalThis.requestAnimationFrame;
declare const cancelAnimationFrame: typeof globalThis.cancelAnimationFrame;
declare const WebSocket: typeof globalThis.WebSocket;
declare const URLSearchParams: typeof globalThis.URLSearchParams;
declare const Blob: typeof globalThis.Blob;
declare const URL: typeof globalThis.URL;
declare const performance: typeof globalThis.performance;

// DOM 元素类型
declare interface HTMLDivElement extends HTMLElement {}
declare interface HTMLParagraphElement extends HTMLElement {}
declare interface HTMLVideoElement extends HTMLElement {
  readonly width: number;
  readonly height: number;
  autoplay: boolean;
  playsInline: boolean;
  src: string;
  onplay: ((this: HTMLVideoElement, ev: Event) => any) | null;
  onpause: ((this: HTMLVideoElement, ev: Event) => any) | null;
}
declare interface HTMLCanvasElementElement extends HTMLElement {}
declare interface MouseEvent extends Event {
  clientX: number;
  clientY: number;
  target: EventTarget | null;
}
declare interface IntersectionObserver extends EventTarget {
  observe(target: Element): void;
  unobserve(target: Element): void;
  disconnect(): void;
}
declare interface EventTarget {}
declare interface Event {}
declare interface HTMLMediaElement extends HTMLElement {
  readonly duration: number;
  readonly paused: boolean;
  play(): Promise<void>;
  pause(): void;
}
declare interface FormData {}
declare interface MediaStream {}

// React 相关
declare namespace JSX {
  interface IntrinsicElements {
    'antd-list': React.DetailedHTMLProps<React.HTMLAttributes<HTMLDivElement>, HTMLDivElement>;
    'antd-title': React.DetailedHTMLProps<React.HTMLAttributes<HTMLHeadingElement>, HTMLHeadingElement>;
  }
}

// Ant Design 组件类型声明
declare module 'antd' {
  import React from 'react';

  const List: React.ComponentType<any>;
  const Title: React.ComponentType<any>;

  export { List, Title };
}

// React 全局命名空间
declare namespace React {
  interface ComponentProps<T> {
    children?: React.ReactNode;
    [key: string]: any;
  }
}

// 修复 HTMLCanvasElement 的重复声明
declare interface HTMLCanvasElement {
  readonly width: number;
  readonly height: number;
  getContext(contextId: '2d'): CanvasRenderingContext2D | null;
  getContext(contextId: 'webgl'): WebGLRenderingContext | null;
  getContext(contextId: 'webgl2'): WebGL2RenderingContext | null;
  toDataURL(type?: string, quality?: number): string;
}

// 导出全局类型
export {};