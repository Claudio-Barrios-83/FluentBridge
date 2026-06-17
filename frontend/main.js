const { app, BrowserWindow } = require('electron');
const { spawn } = require('child_process');
const net = require('net');
const path = require('path');

let mainWindow;
let pythonProcess;
const BACKEND_HOST = '127.0.0.1';
const BACKEND_PORT = 8888;

function createWindow() {
    mainWindow = new BrowserWindow({
        width: 1100,
        height: 850,
        webPreferences: {
            nodeIntegration: true,
            contextIsolation: false
        },
        title: "FluentBridge Pro - Interview Mode"
    });

    mainWindow.loadFile('index.html');

    mainWindow.on('closed', () => {
        mainWindow = null;
    });
}

function startPythonBackend() {
    // Detectar si estamos en Windows o Linux/Mac
    const isWin = process.platform === "win32";
    const pythonSubPath = isWin ? ['venv', 'Scripts', 'python.exe'] : ['venv', 'bin', 'python'];
    
    const venvPath = path.join(__dirname, '..', ...pythonSubPath);
    const scriptPath = path.join(__dirname, '..', 'main.py');

    console.log(`Iniciando backend en ${process.platform}: ${venvPath} ${scriptPath}`);
    
    pythonProcess = spawn(venvPath, [scriptPath], {
        stdio: 'inherit',
        shell: isWin // Necesario en algunos entornos de Windows
    });

    pythonProcess.on('error', (err) => {
        console.error('Fallo al iniciar el backend de Python:', err);
    });
}

function isBackendRunning(host = BACKEND_HOST, port = BACKEND_PORT) {
    return new Promise((resolve) => {
        const socket = new net.Socket();

        socket.setTimeout(400);

        socket.once('connect', () => {
            socket.destroy();
            resolve(true);
        });

        const handleClosed = () => {
            socket.destroy();
            resolve(false);
        };

        socket.once('timeout', handleClosed);
        socket.once('error', handleClosed);
        socket.connect(port, host);
    });
}

app.on('ready', async () => {
    const backendAlreadyRunning = await isBackendRunning();
    if (backendAlreadyRunning) {
        console.log(`Backend ya activo en ws://${BACKEND_HOST}:${BACKEND_PORT}. Reutilizando instancia existente.`);
    } else {
        startPythonBackend();
    }

    createWindow();
});

app.on('window-all-closed', () => {
    if (process.platform !== 'darwin') {
        app.quit();
    }
});

app.on('quit', () => {
    if (pythonProcess) {
        console.log('Cerrando backend de Python...');
        pythonProcess.kill();
    }
});
