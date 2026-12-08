import React from 'react';
import { Outlet } from 'react-router-dom';
import { Sidebar } from './Sidebar';

export const MainLayout: React.FC = () => {
    return (
        <div className="flex h-dvh w-full flex-col overflow-hidden bg-black text-white md:flex-row">
            <Sidebar />

            <main className="min-h-0 min-w-0 flex-1 overflow-y-auto">
                <Outlet />
            </main>
        </div>
    );
};
