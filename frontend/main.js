const { app, BrowserWindow } = require('electron');
const { spawn } = require('child_process');
const net = require('net');
const path = require('path');

let mainWindow;
let pythonProcess = null;
let backendStartedByElectron = false;
let isQuitting = false;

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
        title: 'FluentBridge Pro - Interview Mode'
    });

    mainWindow.loadFile('index.html');

    mainWindow.on('closed', () => {
        mainWindow = null;
    });
}

function startPythonBackend() {
    const isWin = process.platform === 'win32';
    const pythonSubPath = isWin ? ['venv', 'Scripts', 'python.exe'] : ['venv', 'bin', 'python'];
    const projectRoot = path.join(__dirname, '..');
    const pythonPath = path.join(projectRoot, ...pythonSubPath);
    const scriptPath = path.join(projectRoot, 'main.py');

    console.log(`Iniciando backend en ${process.platform}: ${pythonPath} ${scriptPath}`);

    pythonProcess = spawn(pythonPath, [scriptPath], {
        cwd: projectRoot,
        stdio: 'inherit',
        shell: false,
        windowsHide: true
    });
    backendStartedByElectron = true;

    pythonProcess.on('error', (err) => {
        console.error('Fallo al iniciar el backend de Python:', err);
    });

    pythonProcess.on('exit', (code, signal) => {
        console.log(`Backend finalizado. code=${code} signal=${signal}`);
        pythonProcess = null;
        backendStartedByElectron = false;
    });
}

function stopPythonBackend() {
    return new Promise((resolve) => {
        if (!pythonProcess || !backendStartedByElectron) {
            resolve();
            return;
        }

        const managedProcess = pythonProcess;
        const pid = managedProcess.pid;
        let finished = false;

        const finish = () => {
            if (finished) {
                return;
            }
            finished = true;
            pythonProcess = null;
            backendStartedByElectron = false;
            resolve();
        };

        console.log(`Cerrando backend de Python (pid=${pid})...`);
        managedProcess.once('exit', finish);

        if (process.platform === 'win32') {
            const killer = spawn('taskkill', ['/pid', String(pid), '/T', '/F'], {
                stdio: 'ignore',
                windowsHide: true
            });

            killer.once('error', (err) => {
                console.error('Fallo al cerrar el backend con taskkill:', err);
                try {
                    managedProcess.kill();
                } catch (killError) {
                    console.error('Fallo al cerrar el backend de Python:', killError);
                    finish();
                }
            });

            killer.once('exit', () => {
                setTimeout(finish, 250);
            });
            return;
        }

        try {
            managedProcess.kill('SIGTERM');
        } catch (err) {
            console.error('Fallo al cerrar el backend de Python:', err);
            finish();
        }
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

app.on('before-quit', async (event) => {
    if (isQuitting) {
        return;
    }

    isQuitting = true;
    event.preventDefault();
    await stopPythonBackend();
    app.quit();
});
