import React from 'react';
import { Outlet } from 'react-router-dom';
import { Sidebar } from './Sidebar';

export const MainLayout: React.FC = () => {
    return (
        <div className="flex w-full flex-col overflow-hidden bg-black text-white max-md:fixed max-md:inset-0 md:h-dvh md:flex-row">
            <Sidebar />

            <main className="min-h-0 min-w-0 flex-1 overflow-y-auto max-md:overscroll-y-contain">
                <Outlet />
            </main>
        </div>
    );
};
