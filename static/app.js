document.addEventListener('DOMContentLoaded', function() {
    const selectDescarga = document.getElementById('tipoDescarga');
    const campoAnio = document.getElementById('campoAnio');
    const campoMes = document.getElementById('campoMes');
    const campoAnios = document.getElementById('campoAnios');
    const idSistema = document.getElementById('idSistema');
    const anio = document.getElementById('anio');
    const mes = document.getElementById('mes');
    const aniosMultiple = document.getElementById('anios');
    const edicion = document.getElementById('edicion');
    const btnIniciar = document.getElementById('btnIniciar');
    const resultsPanel = document.getElementById('resultsPanel');
    const resultsContent = document.getElementById('resultsContent');

    const API_BASE = 'http://localhost:8000';

    function mostrarCampos(tipo) {
        const campos = {
            'anio': [campoAnio, campoMes, campoAnios],
            'mes': [campoMes, campoAnio, campoAnios],
            'multiples': [campoAnios, campoAnio, campoMes]
        };
        [campoAnio, campoMes, campoAnios].forEach(c => c.hidden = true);
        if (campos[tipo]) campos[tipo].forEach(c => c.hidden = false);
    }

    mostrarCampos(selectDescarga.value);
    selectDescarga.addEventListener('change', function() {
        mostrarCampos(this.value);
    });

    resultsPanel.hidden = true;

    const camposValidar = {
        'anio': { campo: anioInput, etiqueta: 'año' },
        'mes': { campo: `${anioInput}.trim() && ${mesInput}.trim()`, mensaje: 'Por favor ingresa año y mes' },
        'multiples': { campo: aniosMultipleInput.trim(), mensaje: 'Por favor ingresa los años (separados por coma)' }
    };

    btnIniciar.addEventListener('click', async function() {
        const tipo = selectDescarga.value;
        const id = idSistema.value.trim();
        const ed = edicion.value.trim() || '00001';
        const anioInput = anio.value.trim();
        const mesInput = mes.value.trim();
        const aniosMultipleInput = aniosMultiple.value.trim();
        let endpoint, method, data;

        if (!id) return showResults('error', 'Por favor ingresa el ID de sistema');

        let camposValidados;
        switch(tipo) {
            case 'anio':
                if (!anioInput) return showResults('error', 'Por favor ingresa el año');
                endpoint = '/api/v1/descargar/anio';
                method = 'POST';
                data = { id_sistema: id, anio: anioInput, edicion: ed };
                showResults('info', `Iniciando descarga de todo el año ${anioInput}...`);
                break;
            case 'mes':
                if (!anioInput || !mesInput) return showResults('error', 'Por favor ingresa año y mes');
                endpoint = '/api/v1/descargar/mes';
                method = 'GET';
                data = { id_sistema: id, anio: anioInput, mes: mesInput, edicion: ed };
                break;
            case 'multiples':
                if (!aniosMultipleInput) return showResults('error', 'Por favor ingresa los años (separados por coma)');
                endpoint = '/api/v1/descargar/anios-multiples';
                method = 'POST';
                data = { id_sistema: id, anios: aniosMultipleInput.split(',').map(a => a.trim()), edicion: ed };
                showResults('info', `Iniciando descarga múltiple de los años ${aniosMultipleInput.split(',').join(', ')}...`);
                break;
            default:
                return showResults('error', 'Tipo de descarga no válido');
        }

try {
            if (method === 'POST') {
                await fetch(`${API_BASE}${endpoint}`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(data)
                });
                setTimeout(() => showResults('success', 'Descarga iniciada en segundo plano'), 500);
            } else {
                const params = new URLSearchParams(data).toString();
                const response = await fetch(`${API_BASE}${endpoint}?${params}`);
                const result = await response.json();
                const filesList = result.detalle?.map(r => `${r.fecha}: ${r.estado}`) || [];
                showResults('info', `Descarga completada: ${result.total_descargados} archivos.\n${filesList.join('\n') || 'Revisa el log del servidor para ver el progreso.'}`);
            }
        } catch (error) {
            showResults('error', `Error al conectar con la API: ${error.message}`);
        }
    });

    function showResults(type, message) {
        resultsPanel.hidden = false;
        let statusClass = 'info';
        let statusIcon = 'ℹ️';

        if (type === 'success') {
            statusClass = 'success';
            statusIcon = '✅';
        } else if (type === 'error') {
            statusClass = 'error';
            statusIcon = '❌';
        }

        resultsContent.innerHTML = `
            <div class="status-${statusClass}">
                <div class="status-icon">${statusIcon}</div>
                <pre class="status-message">${message}</pre>
            </div>
        `;
    }
});