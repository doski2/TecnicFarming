import express from 'express';
import { createServer } from 'http';
import dotenv from 'dotenv';
import path from 'path';
import { fileURLToPath } from 'url';
import fs from 'fs';
import TelemetryService, { resolvePipeName } from './src/services/telemetry.js';

// Cargar variables de entorno
dotenv.config();

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

// Inicializar Express
// Solo acceso local por defecto (HOST=0.0.0.0 en .env para abrirlo a la red)
const HOST = process.env.HOST || '127.0.0.1';
const PORT = process.env.SOCKET_IO_PORT || 8080;   // nombre heredado: ya no hay Socket.io, solo HTTP

const app = express();
const httpServer = createServer(app);

// Middleware
app.use(express.json({ limit: '10kb' }));

// La interfaz es la GUI de escritorio en Python (el dashboard web y Socket.io se retiraron el 2026-10-31).
app.get('/', (req, res) => {
  res.type('text/plain; charset=utf-8').send(
    'TecnicFarming backend. La interfaz es la GUI de escritorio: start_eficiencia.bat\n' +
    'API: /api/health · /api/telemetry/current · /api/telemetry/status\n');
});

// Crear carpeta logs + rotar al arrancar (debug.log → debug.prev.log)
const LOGS_DIR = path.join(__dirname, 'logs');
const LOG_FILE = path.join(LOGS_DIR, 'debug.log');
const LOG_PREV = path.join(LOGS_DIR, 'debug.prev.log');

if (!fs.existsSync(LOGS_DIR)) {
  fs.mkdirSync(LOGS_DIR);
}
if (fs.existsSync(LOG_FILE)) {
  try { fs.renameSync(LOG_FILE, LOG_PREV); } catch (_) { /* sin permisos, continuar */ }
}

// Logger simple (escritura en stream: no bloquea el event loop)
const logStream = fs.createWriteStream(LOG_FILE, { flags: 'a', encoding: 'utf8' });
logStream.on('error', () => { /* sin permisos de escritura: seguir solo con consola */ });

const logger = {
  info: (msg) => {
    const output = `[INFO] ${new Date().toISOString()} - ${msg}`;
    console.log(output);
    logStream.write(output + '\n');
  },
  error: (msg) => {
    const output = `[ERROR] ${new Date().toISOString()} - ${msg}`;
    console.error(output);
    logStream.write(output + '\n');
  },
  warn: (msg) => {
    const output = `[WARN] ${new Date().toISOString()} - ${msg}`;
    console.warn(output);
    logStream.write(output + '\n');
  }
};

// RUTAS
app.get('/api/health', (req, res) => {
  res.json({ status: 'OK', timestamp: new Date().toISOString() });
});

app.get('/api/config', (req, res) => {
  res.json({
    updateFrequency: process.env.UPDATE_FREQUENCY_MS || 33,
    maxBufferSize: process.env.MAX_BUFFER_SIZE || 1000
  });
});

// Instancia del servicio de telemetría
logger.info('Creando instancia de TelemetryService...');
const telemetryService = new TelemetryService(logger);
logger.info('✓ TelemetryService creado');

app.get('/api/telemetry/status', (req, res) => {
  const data = telemetryService.getCurrentData();
  res.json({
    pipeConnected: telemetryService.isConnected,
    isRealData: data.isRealData,
    rpm: data.engineSpeed || data.rpm || 0,
    speed: data.speed || 0,
    vehicleName: data.vehicleName || '',
    telemetrySource: data.telemetrySource || ''
  });
});

// Último payload completo. Lo lee la GUI de escritorio en Python (Scripts/efficiency_gui.py, --source http)
// sin dependencias externas.
app.get('/api/telemetry/current', (req, res) => {
  res.json(telemetryService.getCurrentData());
});

// Telemetría: se inicia tras enlazar HTTP (evita bucle si el puerto 8080 está ocupado)
let emissionCount = 0;
const LOG_EVERY = Math.max(1, Math.round(1000 / (parseInt(process.env.UPDATE_FREQUENCY_MS) || 33)));

function startTelemetryCollection() {
  logger.info('Iniciando recolección de datos...');
  telemetryService.startCollecting((data) => {
    emissionCount++;
    if (emissionCount % LOG_EVERY === 0 && data.isRealData) {
      logger.info(`✓ FS25 activo: RPM=${Math.round(data.engineSpeed || data.rpm)}, Fuel=${Math.round(data.fuelPercentage ?? data.fuelLevel)}%`);
    }
  });
  logger.info('✓ Recolección iniciada - ESPERANDO CONEXIÓN A FS25');
}

// Manejo de errores
process.on('uncaughtException', (err) => {
  logger.error(`Excepción no capturada: ${err.message}`);
  logger.error(err.stack);
});

process.on('unhandledRejection', (reason, promise) => {
  logger.error(`Promesa rechazada no manejada: ${reason}`);
});

// INICIAR SERVIDOR
httpServer.on('error', (err) => {
  if (err.code === 'EADDRINUSE') {
    logger.error(`Puerto ${PORT} ya en uso. Cierra la otra ventana del backend o ejecuta stop_dashboard.bat`);
    process.exit(1);
  }
  logger.error(`Error HTTP: ${err.message}`);
  process.exit(1);
});

httpServer.listen(PORT, HOST, () => {
  logger.info(`═════════════════════════════════════════════════════`);
  logger.info(`🚀 TecnicFarming Backend - INICIADO`);
  logger.info(`═════════════════════════════════════════════════════`);
  logger.info(`✓ HTTP escuchando en: http://${HOST}:${PORT}`);
  const updateMs = parseFloat(process.env.UPDATE_FREQUENCY_MS) || 33;
  logger.info(`✓ Named Pipe SHTelemetry: ${resolvePipeName()}`);
  logger.info(`✓ Update frequency: ${updateMs}ms (${Math.round(1000 / updateMs)} FPS)`);
  logger.info(`✓ Environment: ${process.env.NODE_ENV || 'development'}`);
  logger.info(`═════════════════════════════════════════════════════`);
  logger.info(`📍 La interfaz es la GUI de escritorio: start_eficiencia.bat`);
  logger.info(`═════════════════════════════════════════════════════`);
  startTelemetryCollection();
});

export { app, httpServer, logger };
