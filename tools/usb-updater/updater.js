const {files, deviceCode} = JSON.parse(document.querySelector('#package').textContent);
const button = document.querySelector('#flash');
const status = document.querySelector('#status');
const progress = document.querySelector('progress');
const encoder = new TextEncoder();
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const EOF = '\x04';

class RawRepl {
  constructor(port) {
    this.reader = port.readable.getReader();
    this.writer = port.writable.getWriter();
    this.inbox = '';
  }

  send(data) {
    return this.writer.write(typeof data === 'string' ? encoder.encode(data) : data);
  }

  async fill(deadline) {
    const ms = deadline - Date.now();
    if (ms <= 0) throw new Error('REPL_TIMEOUT');
    let timer;
    try {
      const result = await Promise.race([
        this.reader.read(),
        new Promise((_, reject) => {
          timer = setTimeout(() => reject(new Error('REPL_TIMEOUT')), ms);
        }),
      ]);
      if (result.done) throw new Error('DISCONNECTED');
      this.inbox += String.fromCharCode(...result.value);
    } finally {
      clearTimeout(timer);
    }
  }

  async take(count) {
    const deadline = Date.now() + 6000;
    while (this.inbox.length < count) await this.fill(deadline);
    const value = this.inbox.slice(0, count);
    this.inbox = this.inbox.slice(count);
    return value;
  }

  async until(marker, ms = 7500) {
    const deadline = Date.now() + ms;
    let at;
    while ((at = this.inbox.indexOf(marker)) === -1) await this.fill(deadline);
    const value = this.inbox.slice(0, at);
    this.inbox = this.inbox.slice(at + marker.length);
    return value;
  }

  async enter() {
    await this.send('\r\x03\x03');
    await sleep(220);
    await this.send('\x02');
    await sleep(80);
    await this.send('\r\x01');
    await this.until('raw REPL; CTRL-B to exit');
    await this.until('>');
  }

  async paste(code) {
    await this.send('\x05A\x01');
    const reply = await this.take(2);
    if (reply !== 'R\x01') throw new Error('RAW_PASTE_UNAVAILABLE');
    const size = await this.take(2);
    const increment = size.charCodeAt(0) + 256 * size.charCodeAt(1);
    if (!increment || increment > 32768) throw new Error('FLOW_CONTROL');
    let remaining = increment;
    const bytes = encoder.encode(code);
    for (let offset = 0; offset < bytes.length;) {
      while (remaining === 0 || this.inbox.length) {
        const flow = await this.take(1);
        if (flow === EOF) {
          await this.send(EOF);
          throw new Error('PASTE_REJECTED');
        }
        if (flow !== '\x01') throw new Error('FLOW_CONTROL');
        remaining += increment;
      }
      const count = Math.min(remaining, bytes.length - offset);
      await this.send(bytes.subarray(offset, offset + count));
      offset += count;
      remaining -= count;
    }
    await this.send(EOF);
    await this.until(EOF);
  }

  async run(code, ms) {
    await this.paste(code);
    const output = await this.until(EOF, ms);
    const error = await this.until(EOF);
    await this.until('>');
    if (error.trim()) throw new Error(error.trim().split('\n').at(-1).trim());
    return output.trim();
  }

  async close() {
    try {
      await this.reader.cancel();
    } finally {
      this.reader.releaseLock();
      this.writer.releaseLock();
    }
  }
}

async function applyUpdate(port, report) {
  await port.open({baudRate: 115200, bufferSize: 16384});
  let repl;
  let committed = false;
  try {
    repl = new RawRepl(port);
    report('Подключаюсь к MicroPython…', 0);
    await repl.enter();
    const manifest = files.map(file => [file.name, file.sha]);
    const setup = 'manifest = ' + JSON.stringify(manifest) + '\n' + deviceCode;
    const needed = JSON.parse(await repl.run(setup, 20000));
    if (!Array.isArray(needed) || needed.some(name => !files.find(file => file.name === name))) {
      throw new Error('UNEXPECTED_MANIFEST');
    }
    const selected = files.filter(file => needed.includes(file.name));
    const total = selected.reduce((sum, file) => sum + file.data.length, 0);
    let sent = 0;
    for (const {name, data} of selected) {
      report('Записываю ' + name + '…', Math.floor(90 * sent / total));
      await repl.run('open(folder + "/' + name + '.new", "wb").close()');
      for (let i = 0; i < data.length; i += 3072) {
        const block = data.slice(i, i + 3072);
        await repl.run('stage(' + JSON.stringify(name) + ', ' + JSON.stringify(block) + ')');
        sent += block.length;
        report('Записываю ' + name + '…', Math.floor(90 * sent / total));
      }
    }
    report('Сверяю файлы на плате…', 94);
    if (await repl.run('install()', 45000) !== 'VERIFIED') throw new Error('VERIFY_FAILED');
    committed = true;
    await repl.paste('import machine, time\nprint("RESET_START")\ntime.sleep_ms(500)\nmachine.reset()\n');
    await repl.until('RESET_START', 3000);
    return selected.length ? 'Запись проверена. Zero перезапускается.' : 'Уже обновлено. Zero перезапускается.';
  } catch (error) {
    if (committed) return 'Файлы записаны и проверены. Коротко нажми RESET на Zero.';
    throw error;
  } finally {
    if (repl) await repl.close().catch(() => {});
    await port.close().catch(() => {});
  }
}

function report(message, value) {
  status.textContent = message;
  progress.value = value;
}

function describe(error) {
  const message = String(error.message || error);
  if (error.name === 'NotFoundError') {
    return 'Порт не выбран. Если список пуст, проверь питание от бейджа и USB-кабель.';
  }
  if (error.name === 'NetworkError') return 'Порт недоступен. Закрой Thonny и попробуй снова.';
  if (message.includes('WRONG_BOARD') || message.includes('NO_SAO_ECO')) {
    return 'Нужен RP2040-Zero с установленной прошивкой SAO Eye A3 ECO.';
  }
  if (message.includes('REPL_TIMEOUT')) {
    return 'Zero не ответил. Нажми RESET, дождись появления COM-порта и попробуй снова.';
  }
  if (message.includes('BACKUP_CONFLICT')) {
    return 'На Zero есть другая версия файла и резервная копия. Установка остановлена.';
  }
  if (message.includes('ENOSPC')) return 'На Zero не хватает места для временных файлов.';
  return 'Обновление прервано. ' + message;
}

if (!navigator.serial) {
  report('Скачай этот файл и открой его напрямую в Chrome или Edge на компьютере с Zero.', 0);
  button.disabled = true;
}

button.addEventListener('click', async () => {
  button.disabled = true;
  try {
    const port = await navigator.serial.requestPort({filters: [{usbVendorId: 0x2e8a}]});
    report(await applyUpdate(port, report), 100);
  } catch (error) {
    report(describe(error), 0);
  } finally {
    button.disabled = false;
  }
});
