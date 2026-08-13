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

    selectDescarga.addEventListener('change', function() {
        switch(this.value) {
            case 'anio':
                campoAnio.hidden = false;
                campoMes.hidden = true;
                campoAnios.hidden = true;
                break;
            case 'mes':
                campoAnio.hidden = true;
                campoMes.hidden = false;
                campoAnios.hidden = true;
                break;
            case 'multiples':
                campoAnio.hidden = true;
                campoMes.hidden = true;
                campoAnios.hidden = false;
                break;
        }
    });

    resultsPanel.hidden = true;

    btnIniciar.addEventListener('click', async function() {
        const tipo = selectDescarga.value;
        const id = idSistema.value.trim();
        const ed = edicion.value.trim() || '00001';
        let endpoint, method, data;

        if (!id) {
            showResults('error', 'Por favor ingresa el ID de sistema');
            return;
        }

        switch(tipo) {
            case 'anio':
                const anioValue = anio.value.trim();
                if (!anioValue) {
                    showResults('error', 'Por favor ingresa el año');
                    return;
                }
                endpoint = `/api/v1/descargar/anio`;
                method = 'POST';
                data = { id_sistema: id, anio: anioValue, edicion: ed };
                showResults('info', `Iniciando descarga de todo el año ${anioValue}...`);
                break;

            case 'mes':
                const anioMes = anio.value.trim();
                const mesValue = mes.value.trim();
                console.log(`Año: ${anioMes}, Mes: ${mesValue}`);
                if (!anioMes || !mesValue) {
                    showResults('error', 'Por favor ingresa año y mes');
                    return;
                }
                endpoint = `/api/v1/descargar/mes`;
                method = 'GET';
                data = { id_sistema: id, anio: anioMes, mes: mesValue, edicion: ed };
                showResults('info', `Descargando mes para el año ${anioMes}...`);
                break;

            case 'multiples':
                const aniosMultipleValue = aniosMultiple.value.trim();
                if (!aniosMultipleValue) {
                    showResults('error', 'Por favor ingresa los años (separados por coma)');
                    return;
                }
                const aniosList = aniosMultipleValue.split(',').map(a => a.trim());
                endpoint = `/api/v1/descargar/anios-multiples`;
                method = 'POST';
                data = { id_sistema: id, anios: aniosList, edicion: ed };
                showResults('info', `Iniciando descarga múltiple de los años ${aniosList.join(', ')}...`);
                break;

            default:
                showResults('error', 'Tipo de descarga no válido');
                return;
        }

        try {
            if (method === 'POST') {
                await fetch(`${API_BASE}${endpoint}`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(data)
                });
                setTimeout(() => showResults('success', 'Descarga iniciada en segundo plano. Revisa el log del servidor para ver el progreso.'), 500);
            } else {
                const params = new URLSearchParams(data).toString();
                const response = await fetch(`${API_BASE}${endpoint}?${params}`);
                const result = await response.json();
                const filesList = result.detalle
                    ? result.detalle.map(r => `${r.fecha}: ${r.estado}`)
                    : 'No se recibieron detalles';
                showResults('info', result.detalle ? `Descarga completada: ${result.total_descargados} archivos.\n${filesList}` : 'Revisa el log del servidor para ver el progreso.');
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