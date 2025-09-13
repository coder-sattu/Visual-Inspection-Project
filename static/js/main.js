// static/js/main.js

document.addEventListener('DOMContentLoaded', (event) => {
    // Establish a connection to the backend Socket.IO server.
    const socket = io();

    // --- Get references to all the HTML elements we need to update ---
    const instructionText = document.getElementById('instruction-text');
    const partIdText = document.getElementById('part-id-text');
    const verdictBox = document.getElementById('verdict-box');
    const verdictText = document.getElementById('verdict-text');
    const connectionDot = document.getElementById('connection-dot');
    const connectionStatus = document.getElementById('connection-status');
    const totalInspected = document.getElementById('total-inspected');
    const totalPassed = document.getElementById('total-passed');
    const totalFailed = document.getElementById('total-failed');

    /**
     * Fetches the latest statistics from the backend /stats endpoint
     * and updates the dashboard cards.
     */
    async function updateStats() {
        try {
            const response = await fetch('/stats');
            if (!response.ok) {
                throw new Error('Network response was not ok');
            }
            const stats = await response.json();
            totalInspected.textContent = stats.total_inspected;
            totalPassed.textContent = stats.total_passed;
            totalFailed.textContent = stats.total_failed;
        } catch (error) {
            console.error('Failed to fetch stats:', error);
        }
    }

    // --- WebSocket Event Listeners ---
    // These functions define what happens when a message is received from the server.

    // Fired when the connection to the server is successfully established.
    socket.on('connect', function() {
        console.log('Connected to server!');
        connectionDot.className = 'connected';
        connectionStatus.textContent = 'Connected';
        // Fetch the latest stats as soon as the page loads and connects.
        updateStats();
    });
    
    // Fired if the connection to the server is lost.
    socket.on('disconnect', function() {
        console.log('Disconnected from server!');
        connectionDot.className = 'disconnected';
        connectionStatus.textContent = 'Disconnected';
    });

    // Listens for 'update_instruction' events from the server to guide the operator.
    socket.on('update_instruction', function(data) {
        console.log('Instruction received:', data.instruction);
        instructionText.textContent = data.instruction;
    });

    // --- NEW: Listen for the successful QR scan event ---
    socket.on('qr_scanned', function(data) {
        console.log('QR Scanned, Part ID:', data.part_id);
        partIdText.textContent = data.part_id; // Update the Part ID immediately
    });

    // Listens for the final 'verdict' event after an inspection is complete.
    socket.on('verdict', function(data) {
        console.log('Verdict received:', data);
        instructionText.textContent = 'Inspection Complete!';
        partIdText.textContent = data.part_id;
        verdictText.textContent = data.verdict;
        verdictBox.className = data.verdict.toLowerCase(); // Adds 'pass' or 'fail' class for styling.
        
        // After a verdict, wait a moment then update the stats.
        setTimeout(updateStats, 500); 
    });

    // Listens for the 'reset_part' event to clear the UI for the next inspection.
    socket.on('reset_part', function() {
        partIdText.textContent = 'N/A';
        verdictBox.className = '';
        verdictText.textContent = '---';
    });
});