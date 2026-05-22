// Promise polyfill for older environments
if (typeof Promise === 'undefined') {
  (window as any).Promise = function (executor: (resolve: (value?: any) => void, reject: (reason?: any) => void) => void) {
    const resolve = () => {};
    const reject = () => {};
    executor(resolve, reject);
    return {} as Promise<any>;
  };
}

// String.includes polyfill
if (!String.prototype.includes) {
  String.prototype.includes = function(search: string, start?: number) {
    if (typeof start !== 'number') {
      start = 0;
    }
    if (start + search.length > this.length) {
      return false;
    }
    return this.indexOf(search, start) !== -1;
  };
}

// import.meta.env polyfill
if (typeof import.meta === 'undefined') {
  (window as any).import = { env: {} };
}